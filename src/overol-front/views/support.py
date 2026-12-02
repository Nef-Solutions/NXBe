"""Sección «Soporte» del cliente y del profesional, y el hilo de mensajes de un ticket.

- Abrir un ticket general (POST /api/tickets/ sin solicitud): consulta general, agregar un oficio
  que no está en el catálogo, o cuenta y suscripción. Los problemas con una solicitud se siguen
  abriendo desde la solicitud, para que soporte vea el detalle.
- Ver todos los tickets propios (también los de solicitudes y apelaciones) y conversar con soporte
  (GET/POST /api/tickets/{id}/messages/). Si el usuario escribe, el ticket vuelve a quedar abierto.
- Overil deja un borrador en SUPPORT_DRAFT_KEY cuando no encuentra un oficio en el catálogo: el
  formulario aparece prellenado y la persona decide si lo envía.

El administrador ve todos los tickets en su «Bandeja de soporte» (views/admin.py), que usa el
mismo hilo (ticket_thread).
"""

import streamlit as st

from core import api_client
from core.constants import MAX_ASUNTO, MAX_TEXTO
from ui.components import _when, empty_state, flash, section, status_badge, thread_message

SUPPORT_DRAFT_KEY = "_support_draft"
OPEN_TICKET_KEY = "_support_open_ticket"
NAV_KEYS = {"cliente": "client_navigation", "profesional": "professional_navigation"}


def open_support_with_draft(role_label, draft):
    """Callback: lleva a «Soporte» con el formulario prellenado (lo usa Overil)."""
    st.session_state[SUPPORT_DRAFT_KEY] = dict(draft or {})
    nav = NAV_KEYS.get(role_label)
    if nav:
        st.session_state[nav] = "Soporte"


def _toggle_ticket(prefix, ticket_id):
    key = f"{OPEN_TICKET_KEY}_{prefix}"
    st.session_state[key] = None if st.session_state.get(key) == ticket_id else ticket_id


def ticket_thread(ticket, viewer_is_admin, prefix):
    """Conversación de un ticket: la descripción inicial, los mensajes y un campo para responder.
    `prefix` distingue las claves (cliente, profesional o admin)."""
    tid = ticket["id"]
    owner = "Tú" if not viewer_is_admin else (ticket.get("user_name") or "Usuario")
    support = "Soporte Overol" if not viewer_is_admin else "Soporte (tú)"

    try:
        messages = api_client.ticket_messages(tid)
    except api_client.ApiError as error:
        st.error(f"No se pudo cargar la conversación. {error}")
        return

    # El primer mensaje del hilo es la misma descripción del ticket (tickets nuevos); los tickets
    # antiguos no la tienen en el hilo, así que se muestra siempre arriba y no se repite.
    description = (ticket.get("description") or "").strip()
    if messages and messages[0].get("sender_role") != "ADMIN" and messages[0].get("body", "").strip() == description:
        messages = messages[1:]
    thread_message(owner, _when(ticket.get("created_at")), description, False)
    for message in messages:
        from_admin = message.get("sender_role") == "ADMIN"
        thread_message(support if from_admin else owner, _when(message.get("created_at")), message.get("body") or "", from_admin)
    if not messages and ticket.get("response"):
        thread_message(support, _when(ticket.get("updated_at")), ticket["response"], True)

    with st.form(f"ticket_reply_{prefix}_{tid}", clear_on_submit=True):
        body = st.text_area(
            "Responder al usuario" if viewer_is_admin else "Escribir a soporte",
            max_chars=MAX_TEXTO,
            key=f"ticket_msg_{prefix}_{tid}",
            placeholder="Escribe tu mensaje" if viewer_is_admin else "Agrega más detalles o responde a soporte",
        )
        sent = st.form_submit_button("Enviar mensaje", key=f"ticket_msg_send_{prefix}_{tid}", icon=":material/send:")
    if sent:
        if not body.strip():
            st.error("Escribe un mensaje.")
            return
        try:
            api_client.send_ticket_message(tid, body)
        except api_client.ApiError as error:
            st.error(f"No se pudo enviar el mensaje. {error}")
            return
        flash("Mensaje enviado. " + ("El usuario recibe una notificación." if viewer_is_admin
                                     else "Soporte te responderá por aquí y te llegará una notificación."))
        st.rerun()


def ticket_header(ticket, viewer_is_admin=False):
    """Título, tipo, estado y origen de un ticket."""
    st.markdown(f"**Ticket #{ticket['id']} · {ticket.get('subject') or ''}**")
    status_badge(api_client.ESTADOS_TICKET.get(ticket.get("status"), ticket.get("status")))
    details = [ticket.get("category_label") or api_client.CATEGORIAS_TICKET.get(ticket.get("category"), "Consulta general")]
    if ticket.get("visit"):
        details.append(f"Solicitud #{ticket['visit']}")
    if viewer_is_admin:
        role = {"CLIENT": "Cliente", "PROFESSIONAL": "Profesional"}.get(ticket.get("user_role"), ticket.get("user_role") or "")
        details.append(" ".join(filter(None, [ticket.get("user_name"), f"({role})" if role else "", ticket.get("user_email")])))
    details.append(_when(ticket.get("created_at")))
    st.caption(" · ".join(d for d in details if d))


def support_page(user, role_label):
    """Sección «Soporte»: nuevo ticket y la lista de tickets propios con su conversación."""
    section("Soporte")
    st.caption(
        "¿Tienes una duda, un problema con tu cuenta o falta un oficio en Overol? Escríbele al "
        "equipo: te responderemos aquí y te llegará una notificación."
    )

    _new_ticket_form(role_label)

    try:
        tickets = api_client.list_tickets()
    except api_client.ApiError as error:
        st.error(f"No se pudieron cargar tus tickets. {error}")
        return

    st.markdown("#### Mis tickets")
    if not tickets:
        empty_state("", "Aún no tienes tickets", "Cuando escribas a soporte, verás aquí la conversación.")
        return

    open_id = st.session_state.get(f"{OPEN_TICKET_KEY}_{role_label}")
    for ticket in tickets:
        tid = ticket["id"]
        with st.container(border=True, key=f"support_ticket_{role_label}_{tid}"):
            ticket_header(ticket)
            is_open = open_id == tid
            st.button(
                "Ocultar conversación" if is_open else "Ver conversación",
                key=f"support_toggle_{role_label}_{tid}",
                icon=":material/expand_less:" if is_open else ":material/forum:",
                on_click=_toggle_ticket,
                args=(role_label, tid),
            )
            if is_open:
                ticket_thread(ticket, False, role_label)


def _new_ticket_form(role_label):
    categories = list(api_client.CATEGORIAS_TICKET_NUEVO)
    prefix = f"support_new_{role_label}"

    draft = st.session_state.pop(SUPPORT_DRAFT_KEY, None)
    if draft:
        # Prellena el formulario con lo que dejó Overil (la persona revisa y decide si lo envía)
        if draft.get("category") in categories:
            st.session_state[f"{prefix}_category"] = draft["category"]
        st.session_state[f"{prefix}_subject"] = (draft.get("subject") or "")[:MAX_ASUNTO]
        st.session_state[f"{prefix}_text"] = (draft.get("description") or "")[:MAX_TEXTO]
        st.session_state[f"{prefix}_expanded"] = True
        st.info("Overil dejó listo este ticket para pedir que agreguemos el oficio. Revísalo y envíalo si te parece.")

    with st.expander("Escribir a soporte", expanded=st.session_state.get(f"{prefix}_expanded", False),
                     icon=":material/support_agent:"):
        with st.form(prefix, clear_on_submit=True):
            category = st.selectbox(
                "Tipo de consulta",
                categories,
                format_func=lambda c: api_client.CATEGORIAS_TICKET[c],
                key=f"{prefix}_category",
            )
            subject = st.text_input("Asunto", max_chars=MAX_ASUNTO, key=f"{prefix}_subject",
                                    placeholder="Ej.: Falta el oficio de reparación de ascensores")
            body = st.text_area("Mensaje", max_chars=MAX_TEXTO, key=f"{prefix}_text",
                                placeholder="Cuéntanos con detalle qué necesitas.")
            sent = st.form_submit_button("Enviar ticket", type="primary", use_container_width=True,
                                         key=f"{prefix}_send", icon=":material/send:")
        st.caption("Si el problema es con una solicitud, ábrelo desde esa solicitud para que soporte vea el detalle.")

    if not sent:
        return
    if not subject.strip():
        st.error("Escribe un asunto.")
        return
    if not body.strip():
        st.error("Escribe tu mensaje para soporte.")
        return
    try:
        created = api_client.create_ticket(None, subject, body, category=category)
    except api_client.ApiError as error:
        st.error(f"No se pudo enviar el ticket. {error}")
        return
    st.session_state.pop(f"{prefix}_expanded", None)
    st.session_state[f"{OPEN_TICKET_KEY}_{role_label}"] = created.get("id")
    flash(f"Ticket #{created.get('id')} enviado a soporte. Te avisaremos cuando responda.")
    st.rerun()
