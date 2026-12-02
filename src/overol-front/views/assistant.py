"""Asistente Overil (POST /api/assistant/chat/) para clientes y profesionales.

Se abre con un círculo fijo al borde derecho de la pantalla, en todas las secciones, y el chat
aparece en un panel lateral derecho. Streamlit no tiene un panel derecho nativo: el círculo y el
panel son contenedores con key («st-key-overil_fab» y «st-key-overil_panel») que style.css fija
a la pantalla. El panel abierto o cerrado se guarda en la sesión.

El backend no guarda la conversación: el historial vive solo en esta sesión de Streamlit (se
mantiene al cambiar de sección). Límites del backend para las consultas que clasifica Gemini:
5 por hora, 10 al día por usuario y 50 al día en total; las preguntas sobre la página y los
saludos tienen respuestas fijas y no cuentan.

Animación tipo chat: al enviar, se ven los puntos de «escribiendo» mientras llega la respuesta
y luego el texto aparece palabra por palabra (st.write_stream). Sin historial se ofrecen
sugerencias para empezar (botones «overil_suggestion_N»).
"""

import re
import time

import streamlit as st

from core import api_client

HISTORY_KEY = "assistant_history"
OPEN_KEY = "_overil_open"
PENDING_KEY = "_overil_pending"
TICKET_DRAFTS_KEY = "_overil_ticket_drafts"  # {posición en el historial: borrador de ticket}
MAX_MENSAJE = 1500
ROLES_CON_ASISTENTE = ("cliente", "profesional")

AVATAR_OVERIL = ":material/smart_toy:"
AVATAR_USER = ":material/person:"

# Animación tipo chat: los puntos de «escribiendo» se ven al menos TYPING_MIN segundos y la
# respuesta aparece palabra por palabra, sin pasar de STREAM_MAX segundos en total.
TYPING_MIN = 0.7
STREAM_MAX = 1.8
STREAM_STEP = 0.035

TYPING_HTML = (
    '<div class="overil-typing" aria-label="Overil está escribiendo">'
    "<span></span><span></span><span></span></div>"
)

SUGERENCIAS = {
    "cliente": (
        ("Tengo una fuga en el baño", ":material/water_drop:"),
        ("¿Cómo funciona la suscripción?", ":material/card_membership:"),
        ("¿Qué es una solicitud urgente?", ":material/bolt:"),
        ("¿Cómo solicito una visita?", ":material/event:"),
    ),
    "profesional": (
        ("¿Cómo funcionan los strikes?", ":material/warning:"),
        ("¿Cómo funciona la verificación?", ":material/verified:"),
        ("¿Cómo me llegan las solicitudes?", ":material/inbox:"),
        ("¿Overol cobra comisión?", ":material/payments:"),
    ),
}

SALUDO = {
    "cliente": (
        "¡Hola! Soy **Overil**, el ayudante de Overol, con el overol puesto. Cuéntame qué se "
        "echó a perder en tu casa y te digo qué oficio buscar. También te explico cómo funciona "
        "la página: suscripción, solicitudes, urgencias y más."
    ),
    "profesional": (
        "¡Hola! Soy **Overil**, el ayudante de Overol. Pregúntame lo que quieras sobre tus "
        "solicitudes, las urgencias y los strikes, tu perfil o la verificación."
    ),
}


def _clear_history():
    st.session_state[HISTORY_KEY] = []
    st.session_state[TICKET_DRAFTS_KEY] = {}


def _ticket_from_overil(role_label, draft):
    # Callback: cierra el panel y lleva a «Soporte» con el ticket prellenado (no lo envía solo)
    from views.support import open_support_with_draft

    st.session_state[OPEN_KEY] = False
    open_support_with_draft(role_label, draft)


def _toggle_panel():
    st.session_state[OPEN_KEY] = not st.session_state.get(OPEN_KEY, False)


def _close_panel():
    st.session_state[OPEN_KEY] = False


def _send_suggestion(text):
    st.session_state[PENDING_KEY] = text


def _go_login():
    # Sin sesión: el panel lleva a la pantalla de ingreso
    st.session_state[OPEN_KEY] = False
    st.session_state["show_login"] = True


def assistant_launcher(user):
    """Círculo del asistente y, si está abierto, su panel. `user` es None sin sesión (el panel pide
    iniciar sesión, porque el backend lo exige). El administrador no usa el asistente."""
    if user is not None and user["role"] not in ROLES_CON_ASISTENTE:
        return

    is_open = st.session_state.get(OPEN_KEY, False)

    with st.container(key="overil_fab_open" if is_open else "overil_fab"):
        # Ícono Material (glifo de un color, que el CSS pinta de ámbar). La etiqueta queda como nombre
        # accesible del botón y se oculta a la vista en style.css.
        st.button(
            "Asistente Overil",
            key="overil_toggle",
            icon=":material/smart_toy:",
            help="Cerrar el asistente Overil" if is_open else "Abrir el asistente Overil",
            on_click=_toggle_panel,
        )

    if not is_open:
        return

    with st.container(key="overil_panel"):
        head = st.columns([6, 1], vertical_alignment="center")
        with head[0]:
            st.markdown("#### Asistente Overil")
        with head[1]:
            st.button("Cerrar", key="overil_close", help="Cerrar el asistente", on_click=_close_panel, icon=":material/close:")

        if user is None:
            st.info(
                "Overil te orienta sobre qué oficio necesitas para arreglar algo en tu hogar. "
                "Para usarlo, inicia sesión: el asistente atiende solo a cuentas registradas."
            )
            st.button("Iniciar sesión o registrarme", key="overil_login", type="primary", icon=":material/login:",
                      use_container_width=True, on_click=_go_login)
            return

        assistant_chat(user)


def assistant_chat(user):
    """El chat de Overil. Las respuestas aparecen como en un chat: primero los puntos de
    «escribiendo» y luego el texto palabra por palabra."""
    role = user["role"] if user["role"] in SALUDO else "cliente"
    st.caption(
        "Overil te orienta sobre qué oficio necesitas y cómo usar Overol. No reemplaza a un "
        "profesional: ante gas, chispas o humo, aléjate y llama a emergencias."
    )
    st.warning(
        "**No escribas datos personales** (RUT, dirección, teléfono, claves): el texto se procesa "
        "con un servicio de Google para generar la respuesta."
    )

    history = st.session_state.setdefault(HISTORY_KEY, [])
    drafts = st.session_state.setdefault(TICKET_DRAFTS_KEY, {})

    history_box = st.container(key="overil_history")
    with history_box:
        with st.chat_message("assistant", avatar=AVATAR_OVERIL):
            st.markdown(SALUDO[role])

        for index, (author, text) in enumerate(history):
            is_user = author == "user"
            with st.chat_message("user" if is_user else "assistant", avatar=AVATAR_USER if is_user else AVATAR_OVERIL):
                if author == "error":
                    st.error(text)
                else:
                    st.markdown(text)
                if index in drafts:
                    _ticket_button(role, index, drafts[index])

    if not history:
        with st.container(key="overil_suggestions"):
            for i, (text, icon) in enumerate(SUGERENCIAS[role]):
                st.button(text, key=f"overil_suggestion_{i}", icon=icon, on_click=_send_suggestion, args=(text,))

    message = st.chat_input("Escríbele a Overil", max_chars=MAX_MENSAJE, key="assistant_input")
    message = message or st.session_state.pop(PENDING_KEY, None)

    if history:
        st.button("Borrar conversación", key="assistant_clear", on_click=_clear_history, icon=":material/delete_sweep:")

    if not message or not message.strip():
        return

    message = message.strip()[:MAX_MENSAJE]
    history.append(("user", message))
    with history_box:
        with st.chat_message("user", avatar=AVATAR_USER):
            st.markdown(message)
        with st.chat_message("assistant", avatar=AVATAR_OVERIL):
            slot = st.empty()
            slot.markdown(TYPING_HTML, unsafe_allow_html=True)
            started = time.monotonic()
            draft = None
            try:
                (reply, draft), author = api_client.assistant_chat(message), "assistant"
            except api_client.ApiError as error:
                reply, author = _error_text(error), "error"
            time.sleep(max(0.0, TYPING_MIN - (time.monotonic() - started)))
            if author == "error":
                slot.error(reply)
            else:
                with slot.container():
                    st.write_stream(_typewriter(reply))
    history.append((author, reply))
    if draft:
        drafts[len(history) - 1] = draft
    st.rerun()


def _ticket_button(role, index, draft):
    """Cuando Overil no encontró un oficio: ofrece pedir a soporte que lo agregue."""
    st.button(
        "Enviar ticket a soporte",
        key=f"overil_ticket_{index}",
        icon=":material/support_agent:",
        help="Abre «Soporte» con el ticket listo para revisar y enviar",
        on_click=_ticket_from_overil,
        args=(role, draft),
    )


def _typewriter(text):
    """Entrega el texto de a una palabra (con sus espacios y saltos de línea) para st.write_stream."""
    pieces = re.findall(r"\S+\s*|\s+", text)
    delay = min(STREAM_STEP, STREAM_MAX / max(len(pieces), 1))
    for piece in pieces:
        yield piece
        time.sleep(delay)


def _error_text(error):
    if error.status == 429:
        return (
            "Llegaste al límite de consultas del asistente (5 por hora y 10 por día; las preguntas "
            "sobre cómo funciona la página no cuentan). "
            f"Inténtalo más tarde. {error}"
        )
    if error.status == 503:
        return "El asistente no está disponible en este momento. Inténtalo más tarde."
    return f"No se pudo enviar tu consulta. {error}"
