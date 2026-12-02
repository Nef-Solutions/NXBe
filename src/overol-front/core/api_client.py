"""
Cliente HTTP para el backend Django de Overol (contrato: documentación de la API del backend).

Los tokens JWT viven en st.session_state (nunca en el navegador):
  - api_access:  token de acceso (15 minutos).
  - api_refresh: token de renovación (7 días).
Si una petición protegida responde 401, se renueva el acceso una vez y se reintenta.
"""

from urllib.parse import urlencode

import requests
import streamlit as st

from core.constants import API_BASE_URL, API_TIMEOUT, BACKEND_URL, DIAS_COMPLETOS

ACCESS_KEY = "api_access"
REFRESH_KEY = "api_refresh"

# Nombres legibles de los campos que devuelve el backend en sus errores
FIELD_LABELS = {
    "email": "Correo",
    "username": "Usuario",
    "first_name": "Nombre",
    "last_name": "Apellido",
    "phone": "Teléfono",
    "rut": "RUT",
    "address": "Dirección",
    "commune": "Comuna",
    "role": "Rol",
    "password": "Contraseña",
    "current_password": "Contraseña actual",
    "new_password": "Nueva contraseña",
    "bio": "Presentación",
    "headline": "Titular",
    "contact_preference": "Preferencia de contacto",
    "privacy_policy_accepted": "Política de privacidad",
    "privacy_policy_version": "Política de privacidad",
    "professional_profile": "Perfil profesional",
    "coverage_communes": "Comunas de cobertura",
    "categories": "Oficio",
    "work_days": "Días de trabajo",
    "work_start": "Hora de inicio",
    "work_end": "Hora de término",
    "is_available": "Disponibilidad",
    "professional": "Profesional",
    "specialty": "Especialidad",
    "problem_description": "Descripción",
    "visit_date": "Fecha",
    "visit_time": "Horario",
    "visit_address": "Dirección de la visita",
    "reason": "Motivo",
    "visit_fee": "Tarifa",
    "code": "Código",
    "id_card_front": "Cédula (frente)",
    "id_card_back": "Cédula (reverso)",
    "message": "Mensaje",
    "image": "Foto",
    "certification": "Certificación",
    "specialties": "Especialidades",
    "years_experience": "Años de experiencia",
    "description": "Descripción",
    "status": "Estado",
}

# Claves de la respuesta de error que no son mensajes para el usuario
HIDDEN_ERROR_KEYS = {"retry_after"}


class ApiError(Exception):
    """Error de la API con un mensaje listo para mostrar al usuario."""

    def __init__(self, message, status=None, data=None):
        super().__init__(message)
        self.status = status
        self.data = data


def _flatten(value):
    if isinstance(value, dict):
        return [m for v in value.values() for m in _flatten(v)]
    if isinstance(value, (list, tuple)):
        return [m for v in value for m in _flatten(v)]
    return [str(value)]


def error_text(status, data):
    """Texto legible para una respuesta de error (o parte de ella)."""
    return _error_message(status, data)


def field_messages(data, field):
    """Mensajes del backend para un campo del error (lista vacía si no hay)."""
    if isinstance(data, dict) and data.get(field):
        return _flatten(data[field])
    return []


def _error_message(status, data):
    """Convierte la respuesta de error de DRF en un texto en español."""
    if status >= 500:
        return "El servidor de Overol tuvo un problema. Intenta nuevamente más tarde."

    if isinstance(data, dict) and data:
        messages = []
        for field, value in data.items():
            if field in HIDDEN_ERROR_KEYS:
                continue
            texts = " ".join(_flatten(value))
            if field in ("detail", "non_field_errors"):
                messages.append(texts)
            else:
                messages.append(f"{FIELD_LABELS.get(field, field)}: {texts}")
        if messages:
            return " ".join(messages)

    if isinstance(data, list) and data:
        return " ".join(_flatten(data))

    return {
        401: "Tu sesión expiró. Vuelve a iniciar sesión.",
        403: "No tienes permiso para realizar esta acción.",
        404: "El recurso solicitado no existe.",
    }.get(status, f"Error inesperado del servidor (código {status}).")


def _send(method, path, payload=None, access=None, files=None):
    """`files` ({campo: (nombre, bytes, tipo)}) envía multipart en vez de JSON."""
    headers = {"Accept": "application/json"}
    if access:
        headers["Authorization"] = f"Bearer {access}"

    extra = {"files": files, "data": payload or {}} if files else {"json": payload}
    try:
        response = requests.request(
            method,
            API_BASE_URL + path.lstrip("/"),
            headers=headers,
            timeout=API_TIMEOUT,
            **extra,
        )
    except requests.RequestException:
        raise ApiError(
            "No se pudo conectar con el servidor de Overol. "
            "Revisa que el backend esté en ejecución."
        )

    try:
        data = response.json() if response.content else None
    except ValueError:
        data = None

    if response.status_code >= 400:
        raise ApiError(_error_message(response.status_code, data), response.status_code, data)

    return data


# ------------------------------------------------------------
# Tokens
# ------------------------------------------------------------

def set_tokens(access, refresh_token):
    st.session_state[ACCESS_KEY] = access
    st.session_state[REFRESH_KEY] = refresh_token


def clear_tokens():
    st.session_state.pop(ACCESS_KEY, None)
    st.session_state.pop(REFRESH_KEY, None)


def get_refresh_token():
    return st.session_state.get(REFRESH_KEY)


def refresh():
    """Pide un nuevo token de acceso. Devuelve True si lo consiguió."""
    refresh_token = st.session_state.get(REFRESH_KEY)
    if not refresh_token:
        return False

    try:
        data = _send("POST", "auth/token/refresh/", {"refresh": refresh_token})
    except ApiError as error:
        if error.status not in (400, 401):
            raise
        # 400/401: el token venció o fue anulado. Si otra pestaña con la misma sesión ya lo
        # rotó, la memoria del servidor tiene el nuevo: se reintenta una vez con ese
        from core.session import get_session_refresh

        newer = get_session_refresh(st.session_state.get("session_token"))
        if not newer or newer == refresh_token:
            clear_tokens()
            return False
        try:
            data = _send("POST", "auth/token/refresh/", {"refresh": newer})
        except ApiError as retry_error:
            if retry_error.status in (400, 401):
                clear_tokens()
                return False
            raise

    st.session_state[ACCESS_KEY] = data["access"]

    # Si el backend rota el token de renovación, se guarda el nuevo
    if data.get("refresh"):
        st.session_state[REFRESH_KEY] = data["refresh"]
        from core.session import update_session_refresh

        update_session_refresh(st.session_state.get("session_token"), data["refresh"])

    return True


def request(method, path, payload=None, auth=True, files=None):
    """Petición a la API. Con auth=True envía el JWT y lo renueva si expiró."""
    if not auth:
        return _send(method, path, payload, files=files)

    if not st.session_state.get(ACCESS_KEY) and not refresh():
        raise ApiError("Tu sesión expiró. Vuelve a iniciar sesión.", 401)

    try:
        return _send(method, path, payload, st.session_state.get(ACCESS_KEY), files)
    except ApiError as error:
        if error.status != 401 or not refresh():
            raise
        return _send(method, path, payload, st.session_state.get(ACCESS_KEY), files)


# ------------------------------------------------------------
# Autenticación y perfil
# ------------------------------------------------------------

def login(email, password):
    """Obtiene los tokens y devuelve el perfil del usuario (GET /auth/me/)."""
    data = _send("POST", "auth/token/", {"email": email, "password": password})
    set_tokens(data["access"], data["refresh"])
    return get_me()


def register(payload):
    return request("POST", "auth/register/", payload, auth=False)


def get_me():
    return request("GET", "auth/me/")


def update_me(**fields):
    """PATCH /auth/me/: phone, address, commune y, para profesionales, bio, headline,
    contact_preference y visit_fee (el backend ignora estos últimos en un cliente)."""
    return request(
        "PATCH",
        "auth/me/",
        {k: v.strip() if isinstance(v, str) else v for k, v in fields.items()},
    )


def upload_profile_photo(file):
    """PUT /auth/me/photo/ multipart (campo photo, JPG o PNG hasta 5 MB). Sube o reemplaza
    la foto personal (cliente o profesional). Devuelve {profile_photo: url}."""
    data = request("PUT", "auth/me/photo/", files={"photo": file}) or {}
    return media_url(data.get("profile_photo"))


def delete_profile_photo():
    """DELETE /auth/me/photo/: quita la foto personal."""
    return request("DELETE", "auth/me/photo/")


def logout():
    """Anula en el backend el token de renovación de esta sesión (POST /auth/logout/)."""
    if not st.session_state.get(REFRESH_KEY):
        return

    # El cuerpo se arma DESPUÉS de renovar: renovar rota el token de renovación
    if not st.session_state.get(ACCESS_KEY) and not refresh():
        return
    try:
        _send("POST", "auth/logout/", {"refresh": st.session_state[REFRESH_KEY]}, st.session_state[ACCESS_KEY])
    except ApiError as error:
        if error.status != 401 or not refresh():
            raise
        _send("POST", "auth/logout/", {"refresh": st.session_state[REFRESH_KEY]}, st.session_state[ACCESS_KEY])


def change_password(current_password, new_password):
    return request(
        "POST",
        "auth/password/change/",
        {"current_password": current_password, "new_password": new_password},
    )


def reset_password(email):
    """Paso 1: el backend envía un código de 6 dígitos (202 exista o no la cuenta)."""
    data = request("POST", "auth/password/reset/", {"email": email.strip().lower()}, auth=False)
    return (data or {}).get("detail", "")


def confirm_password_reset(email, code, new_password):
    """Paso 2: código de 6 dígitos y contraseña nueva. Anula las sesiones abiertas."""
    data = request(
        "POST",
        "auth/password/reset/confirm/",
        {"email": email.strip().lower(), "code": code.strip(), "new_password": new_password},
        auth=False,
    )
    return (data or {}).get("detail", "")


# ------------------------------------------------------------
# Verificación, suscripción, pagos y asistente
# ------------------------------------------------------------

def get_verification_documents():
    return request("GET", "auth/verification/documents/") or {}


def upload_verification_documents(files):
    """files: {"id_card_front"|"id_card_back": (nombre, bytes, tipo)} (multipart)."""
    return request("POST", "auth/verification/documents/", files=files) or {}


def get_verification_messages():
    return request("GET", "auth/verification/messages/") or []


def send_verification_message(message):
    return request("POST", "auth/verification/messages/", {"message": message.strip()})


def get_subscription():
    """Suscripción mensual del usuario (cliente): estado, monto y vencimiento."""
    return request("GET", "payments/subscription/") or {}


def start_subscription_payment():
    """Inicia el pago del plan activo del usuario: devuelve url y token de Webpay (sandbox)."""
    return request("POST", "payments/subscription/transbank/", {}) or {}


def assistant_chat(message):
    """Respuesta de Overil: (texto, borrador_de_ticket). El borrador viene solo cuando Overil no
    encontró un oficio en el catálogo: {category, subject, description} para pedir que se agregue."""
    data = request("POST", "assistant/chat/", {"message": message.strip()}) or {}
    return data.get("reply", ""), data.get("ticket")


def get_categories(include_retired=False):
    """Oficios del catálogo del backend: [{id, name, keywords, home_zones}]. Sin los oficios
    retirados de la plataforma (core.oficios.OFICIOS_EXCLUIDOS), salvo con include_retired=True
    (solo para poner nombre a un oficio que alguien ya tenía)."""
    from core.oficios import oficio_visible

    data = request("GET", "catalog/categories/", auth=False) or []
    items = data.get("results", []) if isinstance(data, dict) else data
    return items if include_retired else [c for c in items if oficio_visible(c.get("name"))]


def get_specialties(category_id):
    """Especialidades de un oficio del backend: [{id, name, category_id}]."""
    return request("GET", f"catalog/specialties/?category_id={int(category_id)}", auth=False) or []


def update_availability(work_days, work_start, work_end, is_available, coverage):
    """Disponibilidad del profesional. Los días van con nombre completo («Lun» → «Lunes»)."""
    return request(
        "PATCH",
        "professionals/me/availability/",
        {
            "work_days": [DIAS_COMPLETOS.get(day, day) for day in work_days],
            "work_start": work_start,
            "work_end": work_end,
            "is_available": bool(is_available),
            "coverage_communes": list(coverage),
        },
    )


def set_accepts_urgent(enabled):
    """El profesional entra o sale del apartado urgente (403 si está suspendido por strikes)."""
    return request("PATCH", "professionals/me/availability/", {"accepts_urgent": bool(enabled)})


# ------------------------------------------------------------
# Apartado urgente: strikes y apelaciones
# ------------------------------------------------------------

ESTADOS_STRIKE = {"ACTIVE": "Vigente", "SERVED": "Cumplido (suspensión)", "REVOKED": "Anulado"}
ESTADOS_APELACION = {"": "Sin apelar", "PENDING": "Apelación en revisión", "ACCEPTED": "Apelación aceptada",
                     "REJECTED": "Apelación rechazada"}


def my_strikes():
    """Strikes del profesional y su estado: {accepts_urgent, active_strikes, strike_limit,
    suspended_until, strikes: [...]}."""
    return request("GET", "urgent/strikes/") or {}


def appeal_strike(strike_id, message):
    """Apela un strike: el backend abre un ticket de soporte."""
    return request("POST", f"urgent/strikes/{int(strike_id)}/appeal/", {"message": message.strip()})


def admin_list_strikes(professional_id=None, appeal_status=None):
    params = {}
    if professional_id:
        params["professional"] = int(professional_id)
    if appeal_status:
        params["appeal_status"] = appeal_status
    query = "?" + urlencode(params) if params else ""
    return request("GET", f"admin/urgent/strikes/{query}")


def admin_add_strike(professional_id, reason):
    return request("POST", "admin/urgent/strikes/", {"professional": int(professional_id), "reason": reason.strip()})


def admin_strike_action(strike_id, action, reason):
    """action: «revoke» (quitar el strike / aceptar apelación) o «reject-appeal»."""
    return request("POST", f"admin/urgent/strikes/{int(strike_id)}/{action}/", {"reason": reason.strip()})


# ------------------------------------------------------------
# Notificaciones y tickets de soporte (etapa E)
# ------------------------------------------------------------

ESTADOS_TICKET = {"OPEN": "Abierto", "IN_REVIEW": "En revisión", "RESOLVED": "Resuelto"}

# Tipos de ticket (SupportTicket.Category). REQUEST se abre desde la solicitud y APPEAL desde «Urgencias».
CATEGORIAS_TICKET = {
    "GENERAL": "Consulta general",
    "NEW_TRADE": "Agregar un oficio",
    "ACCOUNT": "Cuenta o suscripción",
    "REQUEST": "Problema con una solicitud",
    "APPEAL": "Apelación de strike",
}
CATEGORIAS_TICKET_NUEVO = ("GENERAL", "NEW_TRADE", "ACCOUNT")


def list_notifications():
    """GET /notifications/: las del usuario, de la más nueva a la más antigua."""
    data = request("GET", "notifications/") or []
    items = data.get("results", []) if isinstance(data, dict) else data
    return sorted(items, key=lambda n: n.get("created_at") or "", reverse=True)


def unread_notifications():
    """Cantidad de no leídas (None si el backend no responde)."""
    try:
        return sum(1 for n in list_notifications() if not n.get("is_read"))
    except ApiError:
        return None


def read_notification(notification_id):
    return request("POST", f"notifications/{int(notification_id)}/read/", {})


def list_tickets(status=None, category=None):
    """GET /tickets/: los propios (el admin ve todos). `status`: OPEN, IN_REVIEW o RESOLVED;
    `category`: una clave de CATEGORIAS_TICKET."""
    params = "&".join(f"{k}={v}" for k, v in (("status", status), ("category", category)) if v)
    data = request("GET", "tickets/" + (f"?{params}" if params else "")) or []
    items = data.get("results", []) if isinstance(data, dict) else data
    return sorted(items, key=lambda t: t.get("id", 0), reverse=True)


def create_ticket(visit_id, subject, description, category=None):
    """POST /tickets/. Con `visit_id` es un ticket sobre esa solicitud; sin él, uno general
    (`category`: GENERAL, NEW_TRADE o ACCOUNT)."""
    body = {"subject": subject.strip(), "description": description.strip()}
    if visit_id is not None:
        body["visit"] = int(visit_id)
    if category:
        body["category"] = category
    return request("POST", "tickets/", body)


def ticket_messages(ticket_id):
    """GET /tickets/{id}/messages/: el hilo del ticket, del más antiguo al más nuevo."""
    data = request("GET", f"tickets/{int(ticket_id)}/messages/") or []
    return data.get("results", []) if isinstance(data, dict) else data


def send_ticket_message(ticket_id, body):
    """POST /tickets/{id}/messages/. Si escribe el usuario, el ticket vuelve a quedar abierto."""
    return request("POST", f"tickets/{int(ticket_id)}/messages/", {"body": body.strip()})


def resolve_ticket(ticket_id, response):
    return request("POST", f"tickets/{int(ticket_id)}/resolve/", {"response": response.strip()})


def set_ticket_status(ticket_id, status):
    """PATCH /tickets/{id}/status/ (admin): OPEN o IN_REVIEW. Para resolver se usa resolve_ticket."""
    return request("PATCH", f"tickets/{int(ticket_id)}/status/", {"status": status})


# ------------------------------------------------------------
# Oficios del profesional y centro de desarrollo (etapa F)
# ------------------------------------------------------------

MODULOS_CONTENIDO = {"TAX": "Tributario", "SAFETY": "Seguridad", "MANAGEMENT": "Gestión"}


def list_my_trades():
    """GET /professionals/me/trades/: id, category_id, years_experience, description,
    certification, certification_verified, is_active (las especialidades no vienen)."""
    return request("GET", "professionals/me/trades/") or []


def add_trade(category_id, years, description, specialties):
    return request("POST", "professionals/me/trades/", {
        "category_id": int(category_id), "years_experience": int(years or 0),
        "description": description.strip(), "specialties": list(specialties),
    })


def update_trade(trade_id, **fields):
    """PATCH JSON: years_experience, description y specialties. `specialties` REEMPLAZA las del
    oficio (omitirla las conserva; [] las quita todas)."""
    return request("PATCH", f"professionals/me/trades/{int(trade_id)}/", fields)


def upload_trade_certification(trade_id, file):
    """PATCH multipart solo con la certificación del oficio. `file`: (nombre, bytes, tipo).
    PDF, JPG o PNG de hasta 5 MB; el backend valida el contenido real."""
    return request("PATCH", f"professionals/me/trades/{int(trade_id)}/", files={"certification": file})


# ------------------------------------------------------------
# Fotos de trabajos realizados (máximo 3 por profesional)
# ------------------------------------------------------------

MAX_FOTOS_TRABAJO = 3


def media_url(value):
    """URL pública de una foto o certificación. El backend las entrega relativas («/media/...»)
    cuando no usa un bucket: se completan con el dominio del backend (OVEROL_API_URL)."""
    value = (value or "").strip()
    if not value or value.startswith(("http://", "https://")):
        return value
    return BACKEND_URL.rstrip("/") + "/" + value.lstrip("/")


def list_work_photos():
    """GET /professionals/me/work-photos/: [{id, image, created_at}] (image con URL completa)."""
    data = request("GET", "professionals/me/work-photos/") or []
    items = data.get("results", []) if isinstance(data, dict) else data
    return [{**p, "image": media_url(p.get("image"))} for p in items]


def upload_work_photo(file):
    """POST multipart, campo image (JPG o PNG hasta 5 MB). La cuarta foto responde 400."""
    return request("POST", "professionals/me/work-photos/", files={"image": file})


def replace_work_photo(photo_id, file):
    """PUT multipart: reemplaza la imagen de una foto existente sin ocupar un cupo nuevo."""
    return request("PUT", f"professionals/me/work-photos/{int(photo_id)}/", files={"image": file})


def delete_work_photo(photo_id):
    """DELETE: responde 204 y libera el cupo."""
    return request("DELETE", f"professionals/me/work-photos/{int(photo_id)}/")


def deactivate_trade(trade_id):
    """DELETE: desactiva el oficio (no lo borra)."""
    return request("DELETE", f"professionals/me/trades/{int(trade_id)}/")


def list_content():
    """GET /professional-center/content/ (solo profesionales): title, description, module, url, order."""
    data = request("GET", "professional-center/content/") or []
    return data.get("results", []) if isinstance(data, dict) else data


def complete_content(content_id):
    return request("POST", "professional-center/progress/", {"content": int(content_id)})


# ------------------------------------------------------------
# Administración (etapa G)
# ------------------------------------------------------------

ESTADOS_CUENTA = {"ACTIVE": "Activa", "SUSPENDED": "Suspendida", "BLOCKED": "Bloqueada", "DEACTIVATED": "Desactivada"}


def _page(path, page, page_size):
    """Lista paginada del admin: {count, next, previous, results} (page_size máximo 100)."""
    sep = "&" if "?" in path else "?"
    data = request("GET", f"{path}{sep}page={int(page)}&page_size={min(int(page_size), 100)}") or {}
    if isinstance(data, list):  # por si el backend la entrega sin paginar
        return {"count": len(data), "next": None, "previous": None, "results": data}
    return {"count": data.get("count", 0), "next": data.get("next"), "previous": data.get("previous"),
            "results": data.get("results") or []}


def list_pending_verifications(page=1, page_size=10):
    """GET /auth/admin/verifications/: profesionales con verificación pendiente (rol ADMIN)."""
    return _page("auth/admin/verifications/", page, page_size)


def get_pending_verification(professional_profile_id):
    """Detalle de un pendiente: datos, oficios (con certificación) y has_id_card_front/back."""
    data = request("GET", f"auth/admin/verifications/{int(professional_profile_id)}/") or {}
    data["trades"] = [{**t, "certification": media_url(t.get("certification"))} for t in data.get("trades") or []]
    return data


def list_accounts(page=1, page_size=20):
    """GET /auth/admin/accounts/: todas las cuentas, paginadas (rol ADMIN)."""
    return _page("auth/admin/accounts/", page, page_size)


def get_account(user_id):
    """GET /auth/admin/accounts/{id}/: datos básicos y estado de la cuenta."""
    return request("GET", f"auth/admin/accounts/{int(user_id)}/") or {}


def decide_verification(professional_profile_id, decision, reason=""):
    """POST /auth/verification/{id}/{approve|reject}/. Aprobar exige ambos lados de la cédula."""
    return request("POST", f"auth/verification/{int(professional_profile_id)}/{decision}/", {"reason": reason.strip()})


def admin_list_ratings(page=1, page_size=20, review=False, author_role=None, visible=None, q=""):
    """GET /admin/ratings/: comentarios de calificaciones para moderar (rol ADMIN), del más nuevo
    al más antiguo. `review`: solo los que conviene revisar (reportados, trato 1–2 o palabras
    ofensivas); `author_role`: CLIENT o PROFESSIONAL; `visible`: True/False; `q`: texto."""
    from urllib.parse import urlencode

    params = {"review": "true" if review else None, "author_role": author_role,
              "visible": None if visible is None else ("true" if visible else "false"), "q": (q or "").strip() or None}
    query = urlencode({k: v for k, v in params.items() if v})
    return _page("admin/ratings/" + (f"?{query}" if query else ""), page, page_size)


def admin_rating_visibility(rating_id, action, reason=""):
    """POST /admin/ratings/{id}/{hide|show}/: oculta o vuelve a mostrar un comentario (queda en la bitácora)."""
    return request("POST", f"admin/ratings/{int(rating_id)}/{action}/", {"reason": reason.strip()})


def admin_stats():
    """GET /auth/admin/stats/: usuarios (por rol y estado), profesionales por verificación,
    suscripciones vigentes y solicitudes por estado (rol ADMIN)."""
    return request("GET", "auth/admin/stats/") or {}


def set_account_status(user_id, status, reason):
    """POST /auth/admin/accounts/{id}/status/ con ACTIVE, SUSPENDED, BLOCKED o DEACTIVATED y motivo."""
    return request("POST", f"auth/admin/accounts/{int(user_id)}/status/", {"status": status, "reason": reason.strip()})


def download_verification_document(professional_profile_id, side):
    """Descarga privada de la cédula (admin con is_staff). Devuelve (bytes, tipo, nombre)."""
    path = f"admin/verifications/{int(professional_profile_id)}/document/?side={side}"
    for attempt in (1, 2):
        if not st.session_state.get(ACCESS_KEY) and not refresh():
            raise ApiError("Tu sesión expiró. Vuelve a iniciar sesión.", 401)
        try:
            response = requests.request(
                "GET", API_BASE_URL + path,
                headers={"Authorization": f"Bearer {st.session_state.get(ACCESS_KEY)}"},
                timeout=API_TIMEOUT,
            )
        except requests.RequestException:
            raise ApiError("No se pudo conectar con el servidor de Overol. Revisa que el backend esté en ejecución.")
        if response.status_code == 401 and attempt == 1 and refresh():
            continue
        if response.status_code >= 400:
            try:
                data = response.json()
            except ValueError:
                data = None
            raise ApiError(_error_message(response.status_code, data), response.status_code, data)
        disposition = response.headers.get("Content-Disposition", "")
        name = disposition.split("filename=")[-1].strip('"') if "filename=" in disposition else f"cedula_{side}"
        return response.content, response.headers.get("Content-Type", "application/octet-stream"), name


# ------------------------------------------------------------
# Contenidos del centro profesional y bitácora (admin)
# ------------------------------------------------------------

def admin_list_content():
    """GET /admin/professional-center/content/: todos los contenidos, también los ocultos (`is_visible`)."""
    data = request("GET", "admin/professional-center/content/") or []
    return data.get("results", []) if isinstance(data, dict) else data


def admin_create_content(data):
    """POST /admin/professional-center/content/ con title, description, module, url, is_external,
    is_visible y order. Queda en la bitácora."""
    return request("POST", "admin/professional-center/content/", data)


def admin_update_content(content_id, data):
    """PATCH /admin/professional-center/content/{id}/ (edición parcial; sirve para volver a publicar)."""
    return request("PATCH", f"admin/professional-center/content/{int(content_id)}/", data)


def admin_hide_content(content_id):
    """DELETE /admin/professional-center/content/{id}/: no lo borra, lo oculta (is_visible = false)."""
    return request("DELETE", f"admin/professional-center/content/{int(content_id)}/")


# Acciones que registra el backend en AdminAuditLog
ACCIONES_BITACORA = {
    "account_status_change": "Cambio de estado de una cuenta",
    "verification_approve": "Verificación aprobada",
    "verification_reject": "Verificación rechazada",
    "view_verification_document": "Cédula consultada",
    "rating_hide": "Comentario ocultado",
    "rating_show": "Comentario publicado de nuevo",
    "mediate_claim": "Mediación de reclamo",
    "resolve_claim": "Reclamo resuelto",
    "resolve_ticket": "Ticket resuelto",
    "ticket_status_change": "Cambio de estado de un ticket",
    "add_urgent_strike": "Strike agregado",
    "revoke_urgent_strike": "Strike anulado",
    "reject_urgent_strike_appeal": "Apelación de strike rechazada",
    "create_professional_content": "Contenido creado",
    "update_professional_content": "Contenido editado",
    "hide_professional_content": "Contenido ocultado",
}

OBJETOS_BITACORA = {
    "User": "Cuenta", "ProfessionalProfile": "Perfil profesional", "Rating": "Comentario",
    "AfterSalesClaim": "Reclamo", "SupportTicket": "Ticket", "UrgentStrike": "Strike",
    "ProfessionalContent": "Contenido",
}


def admin_audit_log(page=1, page_size=20, action=None, user_id=None, date_from=None, date_to=None):
    """GET /admin/audit-log/ paginado, del más nuevo al más antiguo. Filtros: `action`, `user_id`
    (acciones sobre esa cuenta) y fechas `date_from`/`date_to` (date). Cada elemento:
    id, administrator, administrator_name, administrator_email, action, reason, target_type,
    target_id, created_at."""
    from urllib.parse import urlencode

    params = {
        "action": action,
        "user": int(user_id) if user_id else None,
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
    }
    query = urlencode({k: v for k, v in params.items() if v})
    return _page("admin/audit-log/" + (f"?{query}" if query else ""), page, page_size)
