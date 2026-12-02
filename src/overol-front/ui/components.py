"""Componentes visuales reutilizables (hero, secciones, badges, tarjetas) y carga del CSS."""

import re
from html import escape
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from core.constants import APP_DIR
from ui.brand import TAGLINE, logo_html
from core import catalog_api

# Clase CSS del badge según el estado (ver style.css)
BADGE_CLASSES = {
    "Pendiente": "badge-warn",
    "En revisión": "badge-warn",
    "Abierto": "badge-warn",
    "En mediación": "badge-info",
    "Aceptada": "badge-info",
    "Esperando confirmación": "badge-info",
    "Aprobado": "badge-ok",
    "Finalizada": "badge-ok",
    "Resuelto": "badge-ok",
    "Activo": "badge-ok",
    "Rechazada": "badge-bad",
    "Rechazado": "badge-bad",
    "Cancelada": "badge-bad",
    "Suspendido": "badge-bad",
    "Vencida": "badge-muted",
    "Cerrado": "badge-muted",
    "Cerrada por Overol": "badge-muted",
    # Estados de cuenta (api_client.ESTADOS_CUENTA)
    "Activa": "badge-ok",
    "Suspendida": "badge-warn",
    "Bloqueada": "badge-bad",
    "Desactivada": "badge-muted",
}


def _html(markup: str) -> str:
    """Compacta el HTML en una línea: evita que Markdown lo interprete como bloque de código."""
    return "".join(line.strip() for line in markup.splitlines())


def load_css(path=None):
    """Lee style.css (ubicado en la raíz del proyecto) y lo inyecta en la app."""
    css_path = Path(path) if path else APP_DIR / "style.css"
    css = css_path.read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------
# Mensajes que sobreviven a st.rerun()
# ------------------------------------------------------------

# Avatar del profesional anónimo: la silueta la dibuja style.css («.avatar-anon», con el color del
# texto). Un SVG en línea no sirve: st.markdown lo deja pasar a medias y muestra sus atributos.
AVATAR_ANONIMO = '<span class="avatar-anon" role="img" aria-label="Profesional"></span>'


def flash(message, kind="success"):
    """Encola un mensaje para mostrarlo tras el próximo st.rerun()."""
    st.session_state.setdefault("_flash", []).append((message, kind))


def show_flash():
    """Muestra (y vacía) los mensajes encolados. Se llama una vez por ejecución."""
    icons = {"success": ":material/check_circle:", "warning": ":material/warning:",
             "error": ":material/error:", "info": ":material/info:"}
    for message, kind in st.session_state.pop("_flash", []):
        st.toast(message, icon=icons.get(kind, ":material/check_circle:"))


# ------------------------------------------------------------
# Bloques visuales
# ------------------------------------------------------------

def hero(title, text, eyebrow="", highlight=""):
    """Bloque principal oscuro. `eyebrow`: antetítulo corto; `highlight`: final del título en ámbar."""
    eyebrow_html = f'<div class="eyebrow">{escape(eyebrow)}</div>' if eyebrow else ""
    highlight_html = f" <em>{escape(highlight)}</em>" if highlight else ""
    st.markdown(
        _html(
            f"""
            <div class="hero">
                {eyebrow_html}
                <h1>{escape(title)}{highlight_html}</h1>
                <p>{escape(text)}</p>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def page_header(title, text=""):
    """Encabezado compacto de un panel (en vez de repetir el bloque grande en cada sección)."""
    text_html = f"<p>{escape(text)}</p>" if text else ""
    st.markdown(
        _html(f'<div class="page-header"><h1>{escape(title)}</h1>{text_html}</div>'),
        unsafe_allow_html=True,
    )


def section(title):
    st.markdown(
        f'<div class="section-title">{escape(title)}</div>',
        unsafe_allow_html=True,
    )


def status_badge(status):
    css_class = BADGE_CLASSES.get(status, "badge-muted")
    st.markdown(
        f'<span class="badge {css_class}">{escape(str(status))}</span>',
        unsafe_allow_html=True,
    )


# Ciclo de una solicitud (estados del backend) y finales anticipados
LINEA_TIEMPO = [
    ("PENDING", "Enviada"),
    ("ACCEPTED", "Aceptada"),
    ("PROFESSIONAL_FINISHED", "Trabajo realizado"),
    ("COMPLETED", "Finalizada"),
]
FINALES = {"REJECTED": "Rechazada", "CANCELLED": "Cancelada", "EXPIRED": "Vencida", "FORCED_CLOSED": "Cerrada por Overol"}


def status_timeline(raw_status):
    """Pasos del servicio con el actual destacado. Cada paso tiene texto (no depende del color)."""
    if raw_status in FINALES:
        steps = [("Enviada", "done"), (FINALES[raw_status], "stop")]
    else:
        keys = [key for key, _ in LINEA_TIEMPO]
        current = keys.index(raw_status) if raw_status in keys else 0
        steps = [
            (label, "done" if i < current or raw_status == "COMPLETED" else "current" if i == current else "todo")
            for i, (_, label) in enumerate(LINEA_TIEMPO)
        ]
    current_attr = ' aria-current="step"'
    items = "".join(
        f'<li class="tl-{state}"{current_attr if state in ("current", "stop") else ""}>'
        f'<span class="tl-dot"></span><span class="tl-label">{escape(label)}</span></li>'
        for label, state in steps
    )
    st.markdown(_html(f'<ol class="timeline" aria-label="Estado de la solicitud">{items}</ol>'), unsafe_allow_html=True)


def summary_cards(items):
    """Tarjetas de resumen (cifra grande con etiqueta) en una grilla que se acomoda al ancho.
    `items`: [(etiqueta, valor)]."""
    cards = "".join(
        f'<div class="metric-card summary-card"><div class="metric-number">{escape(str(value))}</div>'
        f'<div class="metric-label">{escape(label)}</div></div>'
        for label, value in items
    )
    st.markdown(_html(f'<div class="summary-grid">{cards}</div>'), unsafe_allow_html=True)


def security_note(text):
    st.markdown(
        _html(
            f"""
            <div class="security-box">
                <b>Seguridad / privacidad</b><br>
                {escape(text)}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def empty_state(icon, title, text=""):
    """Estado vacío amigable (en lugar de un simple st.info)."""
    st.markdown(
        _html(
            f"""
            <div class="empty-state">
                {f'<div class="empty-icon">{icon}</div>' if icon else ''}
                <div class="empty-title">{escape(title)}</div>
                <div class="muted">{escape(text)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def stars(average):
    """Convierte un promedio (0-5) en estrellas: 4.4 -> ★★★★☆"""
    full = max(0, min(5, round(average)))
    return "★" * full + "☆" * (5 - full)


def initials(name):
    parts = [p for p in str(name).split() if p]
    letters = [next((c for c in p if c.isalpha()), "") for p in parts[:2]]
    return "".join(letters).upper() or "?"


def avatar_content(name, photo_url="", anonymous=False):
    """Contenido HTML seguro del círculo de avatar: la foto personal si existe; si no, las
    iniciales (o el ícono anónimo)."""
    if anonymous:
        return AVATAR_ANONIMO
    if photo_url:
        return (
            f'<img class="avatar-photo" src="{escape(photo_url, quote=True)}" '
            f'alt="Foto de {escape(name or "perfil", quote=True)}" loading="lazy">'
        )
    return escape(initials(name))


def format_professional_card(professional, anonymous=False):
    """
    Tarjeta resumen del profesional (lista de resultados), con mini portada.
    anonymous=True (visitantes): no muestra nombre ni apellido (Historia 003).
    """
    total, average = catalog_api.rating(professional)
    trades = catalog_api.trades(professional)

    specialties = [
        x.strip()
        for t in trades
        for x in (t["specialties"] or "").split(",")
        if x.strip()
    ]
    specialty_chips = "".join(
        f'<span class="chip">{escape(s)}</span>' for s in specialties[:4]
    )
    # Oficios como etiquetas (máximo 3 y un «+N»)
    trade_chips = "".join(f'<span class="chip chip-trade">{escape(t["trade"])}</span>' for t in trades[:3])
    if len(trades) > 3:
        trade_chips += f'<span class="chip chip-trade">+{len(trades) - 3}</span>'

    coverage = [
        x.strip() for x in professional["coverage"].split(",") if x.strip()
    ]
    if coverage:
        coverage_text = escape(", ".join(coverage))
    elif anonymous:
        coverage_text = "Visible al iniciar sesión"  # el backend no la entrega a visitantes
    else:
        coverage_text = "Sin cobertura definida"

    if total:
        rating_html = (
            f'<span class="stars">{stars(average)}</span> '
            f'<b>{average}</b> <span class="muted">· {total} opiniones</span>'
        )
    elif total is None and average:
        # Modo api: el listado trae el promedio, pero no la cantidad de opiniones
        rating_html = f'<span class="stars">{stars(average)}</span> <b>{average}</b>'
    else:
        rating_html = '<span class="muted">Aún sin opiniones</span>'

    if professional["visit_fee"]:
        fee = escape(professional["visit_fee"])
    elif anonymous:
        fee = "Al iniciar sesión"  # el backend no la entrega a visitantes
    else:
        fee = "Por definir"
    schedule = escape(professional["schedule"]) if professional["schedule"] else ""

    about = (professional["about"] or "").strip()
    if len(about) > 110:
        about = about[:107].rstrip() + "…"
    about_html = f'<div class="pro-about">{escape(about)}</div>' if about else ""

    if anonymous:
        title = f'Profesional #{professional["id"]}'
        avatar = AVATAR_ANONIMO  # SVG fijo (HTML seguro)
    else:
        title = professional["name"]
        avatar = avatar_content(professional["name"], professional.get("profile_photo"))

    st.markdown(
        _html(
            f"""
            <div class="card pro-card">
                <div class="mini-cover"></div>
                <div class="pro-card-body">
                    <div class="pro-card-head">
                        <div class="mini-avatar">{avatar}</div>
                        <span class="badge badge-ok">Verificado</span>
                    </div>
                    <h3>{escape(title)}</h3>
                    <div class="chips">{trade_chips}</div>
                    {about_html}
                    <div class="chips">{specialty_chips}</div>
                    <div class="pro-meta"><span class="meta-label">Cobertura</span>{coverage_text}</div>
                    {f'<div class="pro-meta"><span class="meta-label">Horario</span>{schedule}</div>' if schedule else ''}
                    <div class="pro-foot">
                        <div class="pro-rating">{rating_html}</div>
                        <div class="pro-fee"><span class="meta-label">Visita</span><b>{fee}</b></div>
                    </div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def contact_box(contact, title):
    """Datos de contacto habilitados tras aceptar la solicitud (Historias 011 y 022).
    `contact`: name, phone, address y commune (el backend los entrega solo a las partes
    de una solicitud aceptada o finalizada)."""
    if not contact:
        return

    phone = contact.get("phone") or ""
    digits = re.sub(r"\D", "", phone)

    links = ""
    if digits:
        links = (
            f' · <a href="https://wa.me/{digits}" target="_blank">WhatsApp</a>'
            f' · <a href="tel:+{digits}">Llamar</a>'
        )

    place = ", ".join(x for x in (contact.get("address"), contact.get("commune")) if x)

    st.markdown(
        _html(
            f"""
            <div class="contact-box">
                <b>{escape(title)}</b><br>
                {escape(contact.get("name") or "")}<br>
                {escape(phone) or "Teléfono no informado"}<br>
                {escape(place) or "Dirección no informada"}<br>
                <span class="muted">Coordinen directamente el servicio{links}</span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


ROLE_CHIPS = {
    None: ("Visitante", "visitante"),
    "cliente": ("Cliente", "cliente"),
    "profesional": ("Profesional", "profesional"),
    "admin": ("Administrador", "admin"),
}


def sidebar_brand():
    """Logo de Overol (con el lema) en la parte superior del menú lateral oscuro."""
    st.markdown(f'<div class="side-brand">{logo_html("dark", "md", tagline=True)}</div>',
                unsafe_allow_html=True)


def navbar(user=None):
    """Barra superior: marca, lema y distintivo del tipo de usuario conectado."""
    label, css = ROLE_CHIPS.get(user["role"] if user else None, ROLE_CHIPS[None])
    name = f" · {escape(user['name'])}" if user else ""

    st.markdown(
        _html(
            f"""
            <div class="navbar">
                <span class="logo">{logo_html("light", "sm")}</span>
                <span class="tagline">{TAGLINE}</span>
                <span class="nav-spacer"></span>
                <span class="role-chip role-{css}">{label}{name}</span>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def _set_section(nav_key, option):
    # Callback: cambia de sección antes de redibujar la página.
    st.session_state[nav_key] = option


# Íconos Material (de un solo color, heredan el color del tema) de las secciones del menú lateral
SECTION_ICONS = {
    "Inicio": ":material/home:",
    "Profesionales": ":material/search:",
    "Buscar profesionales": ":material/search:",
    "Mis solicitudes": ":material/assignment:",
    "Solicitudes": ":material/assignment:",
    "Mis reclamos": ":material/report:",
    "Reclamos": ":material/report:",
    "Notificaciones": ":material/notifications:",
    "Mi perfil": ":material/person:",
    "Cobertura": ":material/location_on:",
    "Suscripción": ":material/credit_card:",
    "Urgencias": ":material/emergency:",
    "Verificación": ":material/badge:",
    "Desarrollo profesional": ":material/school:",
    "Indicadores": ":material/bar_chart:",
    "Usuarios": ":material/group:",
    "Moderación": ":material/star:",
    "Contenidos": ":material/school:",
    "Trazabilidad": ":material/history:",
    "Soporte": ":material/support_agent:",
    "Quiénes somos": ":material/info:",
}

# sidebar() deja aquí un espacio del menú lateral; nav_bar dibuja en él los mismos botones
SIDE_SECTIONS_SLOT = "_side_sections_slot"


def _scroll_to_top():
    """Lleva la página arriba: al cambiar de sección con la página desplazada, Streamlit conserva
    el desplazamiento y la sección nueva se vería a media altura.

    - Cada llamada lleva un número distinto: si el HTML fuera idéntico, Streamlit reutiliza el
      mismo iframe y el script no vuelve a correr (pasaba al abrir un segundo perfil).
    - Sube varias veces durante el primer segundo: la primera vez puede correr antes de que
      Streamlit termine de dibujar la pantalla nueva, y la página quedaba abajo."""
    nonce = st.session_state.get("_scroll_top_nonce", 0) + 1
    st.session_state["_scroll_top_nonce"] = nonce
    html = (
        f"<!-- {nonce} --><script>(function () {{ const up = () => {{ try {{"
        " const d = window.parent.document;"
        " const m = d.querySelector('[data-testid=\"stMain\"]'); if (m) m.scrollTo(0, 0);"
        " window.parent.scrollTo(0, 0); } catch (e) {} };"
        " [0, 60, 150, 300, 500, 800, 1200].forEach((t) => setTimeout(up, t)); })();</script>"
    )
    with st.container(key="scroll_top"):
        try:
            if hasattr(st, "iframe"):
                st.iframe(html, height=1)
            else:
                components.html(html, height=0)
        except Exception:
            pass


# Búsqueda mientras se escribe: st.text_input solo envía el texto al apretar Enter o al salir
# del campo. Este script (componente v2, corre en la página) simula ese Enter cuando la persona
# deja de escribir por un momento, así los resultados se actualizan solos. El campo sigue siendo
# un st.text_input normal (mismo key, mismas pruebas). Si el componente no está disponible, el
# buscador funciona como antes, con Enter.
_LIVE_SEARCH_JS = """
export default function(component) {
    const { data } = component;
    const selector = '.st-key-' + data.key + ' input';
    const wait = data.delay || 400;
    const attach = () => {
        const input = document.querySelector(selector);
        if (!input || input.dataset.overolLive) return;
        input.dataset.overolLive = '1';
        let timer = null;
        let sent = input.value;
        input.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => {
                if (input.value === sent) return;
                sent = input.value;
                input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
            }, wait);
        });
    };
    attach();
    // Streamlit puede volver a dibujar el campo (al cambiar de sección): se reengancha solo
    window.__overolLiveSearch = window.__overolLiveSearch || {};
    if (!window.__overolLiveSearch[data.key]) {
        window.__overolLiveSearch[data.key] = setInterval(attach, 700);
    }
}
"""


@st.cache_resource
def _live_search_component():
    try:
        return st.components.v2.component("overol_live_search", js=_LIVE_SEARCH_JS)
    except Exception:
        return None


def live_search(key, delay_ms=400):
    """Hace que el st.text_input con ese `key` busque mientras se escribe."""
    component = _live_search_component()
    if component is None:
        return
    try:
        with st.container(key=f"live_search_{key}"):
            component(key=f"_live_search_{key}", data={"key": key, "delay": delay_ms})
    except Exception:
        pass


def nav_bar(nav_key, options, extra=None, badges=None):
    """
    Navegación entre secciones, solo en el menú lateral izquierdo (ya no hay barra superior).
    Un botón por opción; el de la sección actual va en ámbar (type="primary").
    Con sesión, sidebar() deja un espacio bajo el saludo y los botones van ahí; el visitante no
    tiene ese espacio, así que aquí se arma su menú lateral (marca, secciones y `extra`).
    La sección elegida se guarda en st.session_state[nav_key], por lo que los callbacks que
    cambian de sección (go_to, deeplinks) siguen funcionando.
    `extra` es una función opcional que dibuja un botón más al final (p. ej. «Ingresar»).
    `badges` ({opción: número}) agrega un contador a la etiqueta, p. ej. «Notificaciones (2)»;
    el valor guardado sigue siendo la opción sin contador.
    Devuelve la opción seleccionada.
    """
    if st.session_state.get(nav_key) not in options:
        st.session_state[nav_key] = options[0]

    current = st.session_state[nav_key]

    def label_for(option):
        count = (badges or {}).get(option)
        # Con contador, espacios no separables: «Notificaciones (2)» queda en una línea
        return f"{option} ({count})".replace(" ", "\u00a0") if count else option

    slot = st.session_state.pop(SIDE_SECTIONS_SLOT, None)
    if slot is None:
        # Visitante (sin sidebar()): su propio menú lateral
        with st.sidebar:
            sidebar_brand()
            st.caption("Explora profesionales sin iniciar sesión.")
            slot = st.container(key="side_sections")

    with slot:
        for i, option in enumerate(options):
            st.button(
                label_for(option),
                key=f"side_{nav_key}_btn_{i}",
                icon=SECTION_ICONS.get(option),
                type="primary" if option == current else "secondary",
                on_click=_set_section,
                args=(nav_key, option),
                use_container_width=True,
            )

    if extra:
        with st.sidebar:
            st.divider()
            extra()

    # Al cambiar de sección (o de pantalla de la cuenta), o al abrir o cerrar el perfil de un
    # profesional, la página vuelve arriba (si no, el perfil se abría a la altura de la tarjeta)
    shown = (current, st.session_state.get("_profile_focus"), st.session_state.get("selected_professional"))
    previous = st.session_state.get(f"_nav_shown_{nav_key}")
    st.session_state[f"_nav_shown_{nav_key}"] = shown
    if previous is not None and previous != shown:
        _scroll_to_top()

    return current


# ------------------------------------------------------------
# Botón «mantén presionado para confirmar» (componente propio)
# ------------------------------------------------------------

_HOLD_BUTTON = components.declare_component(
    "hold_to_confirm",
    path=str(APP_DIR / "ui" / "hold_button"),
)


def hold_to_confirm(key, label="Mantén presionado para confirmar", seconds=1.8):
    """
    Botón que solo confirma si el usuario lo mantiene apretado; mientras tanto se llena
    como una barra de carga. Devuelve True UNA sola vez, cuando se completó la pausa.
    """
    value = _HOLD_BUTTON(label=label, seconds=seconds, key=key, default=None)
    done_key = f"_hold_done_{key}"

    if value and st.session_state.get(done_key) != value:
        st.session_state[done_key] = value
        return True

    return False


# ------------------------------------------------------------
# Mensajes a soporte
# ------------------------------------------------------------

def _when(value):
    """Fecha ISO del backend como dd-mm-aaaa HH:MM (hora local)."""
    from datetime import datetime

    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    return (parsed.astimezone() if parsed.tzinfo else parsed).strftime("%d-%m-%Y %H:%M")


def _read_notification(notification_id):
    # Callback: marca antes de redibujar, así el contador de la barra se actualiza al tiro
    from core import api_client

    try:
        api_client.read_notification(notification_id)
    except api_client.ApiError as error:
        flash(f"No se pudo marcar la notificación. {error}", "warning")


def _read_all_notifications(ids):
    # El backend no tiene «marcar todas»: se marca una por una
    for notification_id in ids:
        _read_notification(notification_id)


def notifications_page(user):
    """Notificaciones del usuario (GET /api/notifications/) con «marcar como leída»."""
    from core import api_client

    section("Notificaciones")

    try:
        items = api_client.list_notifications()
    except api_client.ApiError as error:
        st.error(f"No se pudieron cargar tus notificaciones. {error}")
        return

    if not items:
        empty_state(
            "",
            "No tienes notificaciones",
            "Aquí verás los cambios de tus solicitudes y las respuestas de soporte.",
        )
        return

    unread = [item["id"] for item in items if not item.get("is_read")]

    if unread:
        st.button(
            f"Marcar todas como leídas ({len(unread)})",
            key="notif_read_all",
            on_click=_read_all_notifications,
            args=(unread,),
        )

    for item in items:
        is_read = item.get("is_read")
        state = "notif-read" if is_read else "notif-unread"
        new = "" if is_read else '<span class="badge badge-warn">Nueva</span> '
        visit = f" · Solicitud #{item['related_visit']}" if item.get("related_visit") else ""

        with st.container(border=True, key=f"notif_{item['id']}"):
            st.markdown(
                _html(
                    f"""
                    <div class="notif {state}">
                        <div class="notif-title">{new}{escape(item.get("title") or "")}</div>
                        <div>{escape(item.get("message") or "")}</div>
                        <div class="when">{escape(_when(item.get("created_at")))}{escape(visit)}</div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

            if not is_read:
                st.button(
                    "Marcar como leída",
                    key=f"notif_read_{item['id']}",
                    on_click=_read_notification,
                    args=(item["id"],),
                )


def thread_message(who, created_at, body, from_admin):
    """Un mensaje de un hilo con soporte o con el equipo de verificación."""
    css = "support-admin" if from_admin else "support-user"
    st.markdown(
        _html(
            f"""
            <div class="support-msg {css}">
                <div class="who">{escape(who)} · {escape(created_at)}</div>
                <div>{escape(body)}</div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


def support_box(user, request_id, role_label, tickets, after_create=None):
    """
    Tickets de soporte sobre una solicitud (GET/POST /api/tickets/). El backend guarda una
    descripción y una respuesta del administrador por ticket (no hay hilo de mensajes).
    `tickets`: los del usuario para esta solicitud. `role_label` distingue las claves.
    `after_create(ticket)`: opcional; se llama tras crear el ticket y devuelve el aviso a mostrar
    (el cliente lo usa para ir a «Mis reclamos», donde ve sus tickets).
    """
    from core import api_client
    from core.constants import MAX_ASUNTO, MAX_TEXTO

    open_tickets = [t for t in tickets if t.get("status") != "RESOLVED"]
    title = (
        f"Soporte · {len(tickets)} ticket" + ("" if len(tickets) == 1 else "s")
        + (f" ({len(open_tickets)} abierto" + ("" if len(open_tickets) == 1 else "s") + ")" if open_tickets else "")
        if tickets else "Contactar a soporte"
    )

    with st.expander(title):
        for ticket in tickets:
            with st.container(border=True):
                st.markdown(f"**Ticket #{ticket['id']} · {escape(ticket.get('subject') or '')}**")
                status_badge(api_client.ESTADOS_TICKET.get(ticket.get("status"), ticket.get("status")))
                thread_message("Tú", _when(ticket.get("created_at")), ticket.get("description") or "", False)
                if ticket.get("response"):
                    thread_message("Soporte Overol", _when(ticket.get("updated_at")), ticket["response"], True)

        st.caption(
            "Abre un ticket si tienes un problema con esta solicitud. El equipo de Overol te "
            "responderá aquí y te llegará una notificación."
        )

        with st.form(f"support_form_{role_label}_{request_id}", clear_on_submit=True):
            subject = st.text_input(
                "Asunto",
                max_chars=MAX_ASUNTO,
                placeholder="Ej.: El profesional no llegó a la visita",
                key=f"support_subject_{role_label}_{request_id}",
            )
            body = st.text_area(
                "Tu mensaje para soporte",
                max_chars=MAX_TEXTO,
                placeholder="Cuéntanos qué ocurrió con esta solicitud.",
                key=f"support_text_{role_label}_{request_id}",
            )
            sent = st.form_submit_button(
                "Abrir ticket",
                use_container_width=True,
                key=f"support_send_{role_label}_{request_id}",
            )

        if sent:
            if not subject.strip():
                st.error("Escribe un asunto.")
            elif not body.strip():
                st.error("Escribe tu mensaje para soporte.")
            else:
                try:
                    created = api_client.create_ticket(request_id, subject, body)
                except api_client.ApiError as error:
                    st.error(f"No se pudo abrir el ticket. {error}")
                else:
                    message = after_create(created) if after_create else None
                    flash(message or f"Ticket #{created['id']} abierto. Soporte te responderá aquí.")
                    st.rerun()
