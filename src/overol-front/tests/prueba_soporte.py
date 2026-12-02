"""Sección «Soporte» (cliente y profesional) y bandeja del administrador: tickets generales sin
solicitud (POST /tickets/ con category), la conversación (GET/POST /tickets/{id}/messages/), y el
ticket que Overil deja listo cuando no encuentra un oficio en el catálogo."""

from comun import backend, calls, check, errors, md, new_app, preparar, terminar, texts, toasts

front = preparar()

CLIENTE, PRO, ADMIN = "cliente1@demo.overol.cl", "profesional1@demo.overol.cl", "admin@demo.overol.cl"


def support(email, nav):
    return new_app(front, email, **{nav: "Soporte"})


def keys(at):
    return [b.key for b in at.button if b.key]


# ---------- Cliente: abre un ticket general ----------
at = support(CLIENTE, "client_navigation")
check(not at.exception and "Aún no tienes tickets" in md(at) + texts(at), "[cliente] «Soporte» parte sin tickets")
check(at.selectbox(key="support_new_cliente_category").options == ["Consulta general", "Agregar un oficio", "Cuenta o suscripción"],
      "[cliente] tipos de ticket: consulta general, agregar un oficio y cuenta")
at.button(key="support_new_cliente_send").click().run()
check("Escribe un asunto" in errors(at) and not calls("POST", "/tickets/"), "[cliente] exige asunto")
at.selectbox(key="support_new_cliente_category").set_value("NEW_TRADE")
at.text_input(key="support_new_cliente_subject").input("Falta reparación de ascensores")
at.text_area(key="support_new_cliente_text").input("No encuentro a nadie para el ascensor del edificio")
at.button(key="support_new_cliente_send").click().run()
ticket = backend.tickets[max(backend.tickets)]
check(not at.exception and ticket["visit"] is None and ticket["category"] == "NEW_TRADE"
      and ticket["user"] == backend.by_email(CLIENTE)["id"] and "enviado a soporte" in toasts(at),
      "[cliente] crea un ticket sin solicitud, del tipo «Agregar un oficio»")
TID = ticket["id"]
check(f"Ticket #{TID}" in md(at) and "Agregar un oficio" in texts(at) and "No encuentro a nadie" in md(at),
      "[cliente] el ticket aparece en «Mis tickets» con su conversación abierta")
at.text_area(key=f"ticket_msg_cliente_{TID}").input("Es un ascensor de 4 pisos")
at.button(key=f"ticket_msg_send_cliente_{TID}").click().run()
check(not at.exception and ticket["messages"][-1]["body"] == "Es un ascensor de 4 pisos", "[cliente] agrega un mensaje al hilo")

# ---------- Administrador: lo ve, sabe quién lo envió y responde ----------
at = new_app(front, ADMIN, admin_navigation="Soporte")
check(not at.exception and f"Ticket #{TID}" in md(at) and "Cliente" in texts(at) and CLIENTE in texts(at),
      "[admin] ve el ticket del cliente con su nombre, rol y correo")
at.selectbox(key="support_category_filter").select("Agregar un oficio").run()
check(calls("GET", "/tickets/?status=OPEN&category=NEW_TRADE") and f"Ticket #{TID}" in md(at), "[admin] filtra por tipo")
at.button(key=f"support_toggle_admin_{TID}").click().run()
check("Es un ascensor de 4 pisos" in md(at), "[admin] abre la conversación")
at.text_area(key=f"ticket_msg_admin_{TID}").input("Lo evaluaremos con el equipo")
at.button(key=f"ticket_msg_send_admin_{TID}").click().run()
check(ticket["messages"][-1]["sender_role"] == "ADMIN" and backend.notifications[-1]["title"] == "Nuevo mensaje de soporte"
      and ticket["status"] == "OPEN", "[admin] responde sin cerrar el ticket y el usuario recibe aviso")

at = support(CLIENTE, "client_navigation")
at.button(key=f"support_toggle_cliente_{TID}").click().run()
check("Lo evaluaremos con el equipo" in md(at) and "Soporte Overol" in md(at), "[cliente] ve la respuesta de soporte en el hilo")

# ---------- Profesional: también tiene «Soporte» y no ve tickets ajenos ----------
at = support(PRO, "professional_navigation")
check(not at.exception and f"Ticket #{TID}" not in md(at) and "support_new_profesional_send" in keys(at),
      "[profesional] tiene «Soporte» y no ve los tickets del cliente")
at.selectbox(key="support_new_profesional_category").set_value("ACCOUNT")
at.text_input(key="support_new_profesional_subject").input("No puedo cambiar mi foto")
at.text_area(key="support_new_profesional_text").input("Me sale un error al subirla")
at.button(key="support_new_profesional_send").click().run()
check(backend.tickets[max(backend.tickets)]["category"] == "ACCOUNT"
      and backend.tickets[max(backend.tickets)]["user"] == backend.by_email(PRO)["id"], "[profesional] abre su ticket")

# ---------- Overil sin oficio: ofrece el ticket, prellenado y sin enviarlo solo ----------
before = len(backend.tickets)
at = new_app(front, CLIENTE)
at.button(key="overil_toggle").click().run()
at.chat_input(key="assistant_input").set_value("Necesito reparar el ascensor").run()
check(not at.exception and "No puedo ayudarte con eso" in md(at) and "overil_ticket_1" in keys(at),
      "[Overil] sin oficio en el catálogo: lo dice y ofrece «Enviar ticket a soporte»")
at.button(key="overil_ticket_1").click().run()
check(not at.exception and at.session_state["client_navigation"] == "Soporte" and not at.session_state["_overil_open"]
      and at.text_input(key="support_new_cliente_subject").value == "Agregar un oficio al catálogo"
      and at.text_area(key="support_new_cliente_text").value == "Necesito reparar el ascensor"
      and at.selectbox(key="support_new_cliente_category").value == "NEW_TRADE"
      and len(backend.tickets) == before, "[Overil] lleva a «Soporte» con el ticket listo, sin enviarlo")
at.button(key="support_new_cliente_send").click().run()
check(len(backend.tickets) == before + 1 and backend.tickets[max(backend.tickets)]["category"] == "NEW_TRADE",
      "[Overil] la persona lo envía")

terminar()
