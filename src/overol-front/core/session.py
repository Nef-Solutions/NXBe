"""
Sesión del usuario contra el backend Django.

Usuario actual:
  Sale de GET /api/auth/me/ y se guarda en st.session_state["me"] (current_user()).
  Se vuelve a pedir cada SEGUNDOS_REVALIDAR para notar una cuenta suspendida.

Sesión persistente (sobrevive a recargar la página hasta que vence o el usuario sale):
  1. Toda sesión iniciada se guarda. «Mantener mi sesión iniciada» solo decide si la cookie
     dura 7 días aunque se cierre el navegador; sin marcarla, la cookie es de sesión del
     navegador (se borra al cerrarlo), pero recargar la página no cierra la sesión.
  2. La cookie del navegador (overol_session) lleva «<identificador>.<sobre>»:
     - identificador: 256 bits aleatorios; con él se busca el token de renovación vigente en
       la MEMORIA del servidor de Streamlit (st.cache_resource), indexado por su hash.
     - sobre: el token de renovación CIFRADO y firmado (Fernet) con OVEROL_SESSION_SECRET,
       más su vencimiento. Sirve cuando el servidor de Streamlit se reinició (Streamlit Cloud
       duerme la app o la vuelve a publicar) y la memoria se perdió. Sin la clave no se puede
       leer ni modificar. No lleva datos personales.
     SameSite=Lax, y Secure si la página carga por https o si OVEROL_COOKIE_SECURE=1.
  3. Al recargar, la cookie permite recuperar el token y pedir un acceso nuevo. Cuando el
     backend rota el token de renovación, se actualizan la memoria y la cookie.
  4. La sesión termina a los DIAS_SESION días del ingreso (lo mismo que dura el token del
     backend) o al cerrar sesión: POST /auth/logout/ anula el token y se borran memoria y cookie.

Requiere Streamlit 1.37 o superior (st.context.cookies) y el paquete cryptography.
"""

import base64
import hashlib
import json
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path

import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

from core import api_client
from core.config import cookie_secure, session_secret
from core.constants import API_ROLES, DIAS_SESION

COOKIE_NAME = "overol_session"
USER_KEY = "me"
SEGUNDOS_REVALIDAR = 60
# Clave de cifrado cuando no se define OVEROL_SESSION_SECRET (desarrollo local)
LOCAL_KEY_FILE = Path(__file__).resolve().parent.parent / ".streamlit" / ".session_key"
# Forma de la cookie: identificador y, opcional, el sobre (base64 url-safe), separados por «.»
COOKIE_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}(\.[A-Za-z0-9_=-]{40,2000})?$")


# ------------------------------------------------------------
# Cifrado del sobre de la cookie
# ------------------------------------------------------------

@st.cache_resource
def _fernet():
    """Fernet con la clave de OVEROL_SESSION_SECRET. Sin ella (desarrollo), una clave aleatoria
    guardada en .streamlit/.session_key, para que la sesión sobreviva a reiniciar el servidor."""
    secret = session_secret()
    if not secret:
        try:
            secret = LOCAL_KEY_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            secret = ""
        if not secret:
            secret = secrets.token_urlsafe(32)
            try:
                LOCAL_KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
                LOCAL_KEY_FILE.write_text(secret, encoding="utf-8")
            except OSError:
                pass  # sin disco escribible: la clave dura lo que dure el proceso
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def _seal(refresh_token, expires_at, remember):
    data = {"r": refresh_token, "e": int(expires_at), "p": bool(remember)}
    return _fernet().encrypt(json.dumps(data).encode("utf-8")).decode("ascii")


def _open(envelope):
    """{refresh, expires, remember} del sobre, o None si es inválido, fue alterado o venció."""
    try:
        data = json.loads(_fernet().decrypt(envelope.encode("ascii")))
        sealed = {"refresh": str(data["r"]), "expires": int(data["e"]), "remember": bool(data.get("p", True))}
    except (InvalidToken, ValueError, KeyError, TypeError, UnicodeError):
        return None
    if sealed["expires"] < time.time() or not sealed["refresh"]:
        return None
    return sealed


# ------------------------------------------------------------
# Sesiones persistentes en memoria del servidor
# ------------------------------------------------------------

@st.cache_resource
def _store():
    return {"lock": threading.Lock(), "sessions": {}}


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _remember_in_memory(session_id, refresh_token, expires_at):
    now = datetime.now()
    store = _store()
    with store["lock"]:
        # Limpia de paso las sesiones vencidas
        for key in [k for k, v in store["sessions"].items() if v["expires"] < now]:
            del store["sessions"][key]
        store["sessions"][_hash(session_id)] = {
            "refresh": refresh_token,
            "expires": datetime.fromtimestamp(expires_at),
        }


def _queue_cookie(session_id, refresh_token, expires_at, remember):
    """Deja pendiente escribir la cookie (la escribe render_cookie_script al final de la página).
    Sin «remember» no lleva max-age: el navegador la borra al cerrarse."""
    st.session_state["_set_cookie"] = {
        "value": f"{session_id}.{_seal(refresh_token, expires_at, remember)}",
        "max_age": max(0, int(expires_at - time.time())) if remember else None,
    }


def _keep_session(session_id, expires_at, remember):
    st.session_state["session_token"] = session_id
    st.session_state["_session_expires"] = expires_at
    st.session_state["_session_remember"] = remember


def _forget_session():
    for key in ("session_token", "_session_expires", "_session_remember"):
        st.session_state.pop(key, None)


def create_session(refresh_token, days=DIAS_SESION, remember=True):
    """Guarda la sesión (memoria del servidor + cookie cifrada) y devuelve su identificador."""
    session_id = secrets.token_urlsafe(32)
    expires_at = time.time() + days * 86400
    _remember_in_memory(session_id, refresh_token, expires_at)
    _keep_session(session_id, expires_at, remember)
    _queue_cookie(session_id, refresh_token, expires_at, remember)
    return session_id


def get_session_refresh(token):
    """Token de renovación vigente en memoria para un identificador ('' si no existe o venció)."""
    if not token:
        return ""
    store = _store()
    with store["lock"]:
        entry = store["sessions"].get(_hash(token))
        if entry and entry["expires"] < datetime.now():
            del store["sessions"][_hash(token)]
            entry = None
    return entry["refresh"] if entry else ""


def update_session_refresh(token, refresh_token):
    """El backend rotó el token de renovación: se reemplaza en memoria y en la cookie,
    sin alargar el plazo de la sesión."""
    if not token:
        return
    store = _store()
    with store["lock"]:
        entry = store["sessions"].get(_hash(token))
        if entry:
            entry["refresh"] = refresh_token
    expires_at = st.session_state.get("_session_expires")
    if expires_at:
        _queue_cookie(token, refresh_token, expires_at, st.session_state.get("_session_remember", True))


def delete_session(token):
    if not token:
        return
    store = _store()
    with store["lock"]:
        store["sessions"].pop(_hash(token), None)


# ------------------------------------------------------------
# Usuario actual
# ------------------------------------------------------------

def user_from_me(me):
    """Respuesta de /auth/me/ con las claves que usan las pantallas."""
    role = API_ROLES.get(me.get("role"))
    if not role:
        raise ValueError(f"Rol desconocido del backend: {me.get('role')!r}")

    email = (me.get("email") or "").strip().lower()
    name = f"{(me.get('first_name') or '').strip()} {(me.get('last_name') or '').strip()}".strip()
    return {
        "id": me["id"],
        "email": email,
        "name": name or email,
        "first_name": me.get("first_name") or "",
        "last_name": me.get("last_name") or "",
        "rut": me.get("rut") or "",
        "role": role,
        "active": True,
        "phone": me.get("phone") or "",
        "address": me.get("address") or "",
        "commune": me.get("commune") or "",
        "contact_preference": me.get("contact_preference") or "",
        "bio": me.get("bio") or "",
        "headline": me.get("headline") or "",
        "visit_fee": me.get("visit_fee"),
        "profile_photo": api_client.media_url(me.get("profile_photo")),
        "verification_status": me.get("verification_status"),
        "professional_profile_id": me.get("professional_profile_id"),
    }


def load_user():
    """Pide /auth/me/ y deja el usuario en la sesión. Puede lanzar ApiError o ValueError."""
    user = user_from_me(api_client.get_me())
    st.session_state[USER_KEY] = user
    st.session_state["_me_loaded_at"] = time.time()
    return user


def current_user():
    """Usuario autenticado (o None). Se revalida con el backend cada SEGUNDOS_REVALIDAR."""
    if not st.session_state.get("authenticated"):
        return None

    user = st.session_state.get(USER_KEY)
    if user and time.time() - st.session_state.get("_me_loaded_at", 0) < SEGUNDOS_REVALIDAR:
        return user

    try:
        return load_user()
    except api_client.ApiError as error:
        # 401: el token ya no sirve (sesión vencida, cuenta suspendida o desactivada)
        if error.status == 401:
            return None
        # Backend caído: se sigue con los datos conocidos y se reintenta en la próxima ejecución
        return user
    except ValueError:
        return None


def is_profile_complete(user):
    """Cliente y profesional deben tener teléfono, dirección y comuna antes de entrar."""
    return user["role"] == "admin" or all(user[k] for k in ("phone", "address", "commune"))


def start_session(remember):
    """Tras un login exitoso (tokens ya guardados): carga el usuario y guarda la sesión para
    que sobreviva a recargar la página. `remember` decide si sigue tras cerrar el navegador.
    Puede lanzar ApiError o ValueError."""
    load_user()
    st.session_state["authenticated"] = True
    st.session_state.pop("show_login", None)
    create_session(api_client.get_refresh_token(), remember=remember)


def end_session():
    """Cierra la sesión en el backend, en la memoria del servidor y en el navegador."""
    try:
        api_client.logout()
    except api_client.ApiError:
        pass  # aunque el backend no responda, la sesión local se cierra igual

    delete_session(st.session_state.get("session_token"))
    st.session_state.clear()
    st.session_state["_clear_cookie"] = True


# ------------------------------------------------------------
# Cookie
# ------------------------------------------------------------

def read_session_cookie():
    """Lee la cookie de sesión que envió el navegador (None si no existe o no es compatible)."""
    try:
        value = st.context.cookies.get(COOKIE_NAME)
    except Exception:
        return None

    # Solo se aceptan textos con la forma «identificador[.sobre]»; cualquier otra cosa se ignora
    if isinstance(value, str) and COOKIE_RE.match(value):
        return value

    return None


# Streamlit Community Cloud no le entrega al servidor las cookies propias de la app
# (st.context.cookies llega sin overol_session aunque el navegador la tenga). Este componente
# lee la cookie en el navegador y la devuelve a Python; al llegar el valor, la app se vuelve
# a ejecutar y restore_session la usa.
_COOKIE_BRIDGE_JS = """
export default function(component) {
    const { setStateValue, data } = component;
    const prefix = ((data && data.name) || '') + '=';
    const match = document.cookie.split(';').map((c) => c.trim()).find((c) => c.startsWith(prefix));
    setStateValue('cookie', match ? match.slice(prefix.length) : '');
}
"""


@st.cache_resource
def _cookie_bridge():
    try:
        return st.components.v2.component("overol_cookie_bridge", js=_COOKIE_BRIDGE_JS)
    except Exception:
        return None  # Streamlit sin componentes v2: queda solo st.context.cookies


def read_browser_cookie():
    """Cookie de sesión leída en el navegador (None hasta que el componente responde)."""
    bridge = _cookie_bridge()
    if bridge is None:
        return None
    try:
        result = bridge(key="_overol_cookie_bridge", data={"name": COOKIE_NAME}, on_cookie_change=lambda: None)
        value = getattr(result, "cookie", None)
    except Exception:
        return None
    if isinstance(value, str) and COOKIE_RE.match(value):
        return value
    return None


def restore_session():
    """Si el navegador trae una sesión vigente, la restaura sin pedir la contraseña.
    Usa el token de la memoria del servidor (tiene la última rotación) y, si el servidor se
    reinició y la memoria se perdió, el del sobre cifrado de la cookie."""
    if st.session_state.get("authenticated"):
        return

    cookie = read_session_cookie() or read_browser_cookie()
    # Cada valor de cookie se intenta una sola vez por sesión del navegador
    if not cookie or st.session_state.get("_session_checked") == cookie:
        return

    st.session_state["_session_checked"] = cookie
    session_id, _, envelope = cookie.partition(".")
    sealed = _open(envelope) if envelope else None

    refresh_token = get_session_refresh(session_id) or (sealed["refresh"] if sealed else "")
    if not refresh_token:
        st.session_state["_clear_cookie"] = True  # identificador desconocido, alterado o vencido
        return

    if sealed:
        expires_at, remember = sealed["expires"], sealed["remember"]
    else:  # cookie del formato anterior (solo identificador): la sesión sigue en memoria
        expires_at = _store()["sessions"][_hash(session_id)]["expires"].timestamp()
        remember = True

    api_client.set_tokens(None, refresh_token)
    _remember_in_memory(session_id, refresh_token, expires_at)
    _keep_session(session_id, expires_at, remember)

    try:
        restored = api_client.refresh() and load_user()
    except (api_client.ApiError, ValueError):
        restored = False

    if not restored:
        api_client.clear_tokens()
        delete_session(session_id)
        _forget_session()
        st.session_state.pop("_set_cookie", None)
        st.session_state["_clear_cookie"] = True
        return

    st.session_state["authenticated"] = True


def render_cookie_script():
    """
    Escribe o borra la cookie en el navegador. Se llama una vez por ejecución, al final
    de la página, y solo hace algo cuando hay una orden pendiente.
    """
    pending = st.session_state.pop("_set_cookie", None)
    clear = st.session_state.pop("_clear_cookie", False)

    if not pending and not clear:
        return

    # Secure: siempre con OVEROL_COOKIE_SECURE=1; si no, solo cuando la página carga por https
    secure = (
        "const s = '; Secure';" if cookie_secure()
        else "const s = window.parent.location.protocol === 'https:' ? '; Secure' : '';"
    )
    if pending and COOKIE_RE.match(pending["value"]):
        # Sin max-age es una cookie «de sesión»: el navegador la borra al cerrarse
        max_age = "" if pending.get("max_age") is None else f"max-age={int(pending['max_age'])}; "
        script = (
            secure
            + f"window.parent.document.cookie = '{COOKIE_NAME}={pending['value']}; "
            f"{max_age}path=/; SameSite=Lax' + s;"
        )
    else:
        script = (
            secure
            + f"window.parent.document.cookie = '{COOKIE_NAME}=; max-age=0; path=/; SameSite=Lax' + s;"
        )

    html = f"<script>try {{ {script} }} catch (e) {{}}</script>"

    try:
        if hasattr(st, "iframe"):
            # Streamlit reciente: st.iframe reemplaza a components.v1.html
            st.iframe(html, height=1)
        else:
            import streamlit.components.v1 as components

            components.html(html, height=0)
    except Exception:
        pass
