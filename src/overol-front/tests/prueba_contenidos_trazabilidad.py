"""Pantallas «Contenidos» (GET/POST/PATCH/DELETE /admin/professional-center/content/) y
«Trazabilidad» (GET /admin/audit-log/) del administrador, y el paso de un ticket a
«En revisión» (PATCH /tickets/{id}/status/) en la bandeja de soporte."""

from datetime import date

from comun import backend, calls, check, md, new_app, preparar, terminar, texts, toasts

front = preparar()

CLIENTE, PRO, ADMIN = "cliente1@demo.overol.cl", "profesional1@demo.overol.cl", "admin@demo.overol.cl"
ADMIN_ID = backend.by_email(ADMIN)["id"]


def admin(section_name):
    return new_app(front, ADMIN, admin_navigation=section_name)


# ================= Contenidos =================
at = admin("Contenidos")
check(not at.exception and calls("GET", "/admin/professional-center/content/")
      and "Cómo emitir boletas de honorarios" in md(at) and "Trabajo seguro en altura" in md(at),
      "lista los contenidos del centro profesional")
check("3 contenidos · 3 visibles · 0 ocultos" in texts(at), "resume cuántos hay visibles y ocultos")

# Agregar: validaciones y alta
at.text_input(key="content_new_title").input("Primeros auxilios en obra")
at.text_input(key="content_new_url").input("youtube.com/primeros")
at.button(key="content_new_send").click().run()
check(not calls("POST", "/admin/professional-center/content/") and "http://" in texts(at)
      and at.text_input(key="content_new_title").value == "Primeros auxilios en obra",
      "un enlace sin http(s):// no se envía y el formulario conserva lo escrito")
at.text_input(key="content_new_url").input("https://www.youtube.com/watch?v=auxilios")
at.selectbox(key="content_new_module").select("Seguridad")
at.number_input(key="content_new_order").set_value(2)
at.text_area(key="content_new_description").input("Video de la Mutual")
at.button(key="content_new_send").click().run()
sent = calls("POST", "/admin/professional-center/content/")
new = next((c for c in backend.contents if c["title"] == "Primeros auxilios en obra"), None)
check(not at.exception and sent and new and new["module"] == "SAFETY" and new["order"] == 2
      and new["is_visible"] is True and "agregado" in toasts(at),
      "agrega el contenido con módulo, orden y visible")
check(at.text_input(key="content_new_title").value == "", "tras agregar, el formulario queda vacío")
check(("create_professional_content", ADMIN_ID, new["id"]) in backend.audit_log, "el alta queda en la bitácora")

# Editar
cid = new["id"]
at.button(key=f"content_edit_{cid}").click().run()
at.text_input(key=f"content_{cid}_title").input("Primeros auxilios en la obra")
at.button(key=f"content_save_{cid}").click().run()
check(not at.exception and new["title"] == "Primeros auxilios en la obra" and calls("PATCH", f"/admin/professional-center/content/{cid}/")
      and f"content_save_{cid}" not in [b.key for b in at.button], "edita el título y cierra la edición")

# Ocultar y volver a publicar
at.button(key=f"content_hide_{cid}").click().run()
check(not at.exception and new["is_visible"] is False and calls("DELETE", f"/admin/professional-center/content/{cid}/")
      and "oculto" in toasts(at), "«Ocultar» lo deja oculto (DELETE no lo borra)")
check(any(c["id"] == cid for c in backend.contents) and "1 ocultos" in texts(at), "sigue en la lista como oculto")
at.selectbox(key="content_visibility_filter").select("Ocultos").run()
check("Primeros auxilios en la obra" in md(at) and "Cómo emitir boletas" not in md(at), "filtra los ocultos")
at.button(key=f"content_show_{cid}").click().run()
check(new["is_visible"] is True and "visible" in toasts(at), "«Volver a publicar» lo muestra otra vez")

# El profesional solo ve los visibles
backend.contents[0]["is_visible"] = False
pro = new_app(front, PRO, professional_navigation="Desarrollo profesional")
check(not pro.exception and "Cómo emitir boletas" not in md(pro) and "Primeros auxilios en la obra" in md(pro),
      "el profesional ve lo publicado y no lo oculto")
backend.contents[0]["is_visible"] = True

# Sin permiso
at = new_app(front, CLIENTE, client_navigation="Inicio")
check(not at.exception and "Contenidos" not in " ".join(b.label for b in at.sidebar.button),
      "un cliente no tiene la sección Contenidos")

# ================= Soporte: «En revisión» =================
cliente = backend.by_email(CLIENTE)
backend._create_ticket(cliente, {"subject": "No me llega el correo", "description": "No recibo el código",
                                 "category": "ACCOUNT"})
TID = max(backend.tickets)
at = admin("Soporte")
at.button(key=f"support_review_{TID}").click().run()
check(not at.exception and backend.tickets[TID]["status"] == "IN_REVIEW"
      and calls("PATCH", f"/tickets/{TID}/status/") and "En revisión" in toasts(at),
      "marca el ticket «En revisión»")
check(f"support_review_{TID}" not in [b.key for b in at.button], "un ticket abierto deja de verse en «Abiertos»")
at.radio(key="support_filter").set_value("En revisión").run()
check(any(b.key == f"support_reopen_{TID}" for b in at.button) and any(b.key == f"support_resolve_{TID}" for b in at.button),
      "en «En revisión» se puede volver a «Abierto» o resolver")
at.button(key=f"support_reopen_{TID}").click().run()
check(backend.tickets[TID]["status"] == "OPEN", "vuelve a «Abierto»")

# ================= Trazabilidad =================
at = admin("Trazabilidad")
check(not at.exception and calls("GET", "/admin/audit-log/?page=1&page_size=20"), "carga la bitácora paginada")
table = at.dataframe[0].value
check(list(table.columns) == ["Fecha", "Administrador", "Acción", "Sobre", "Motivo"], "tabla con fecha, administrador, acción, objeto y motivo")
check("Contenido creado" in set(table["Acción"]) and "Cambio de estado de un ticket" in set(table["Acción"])
      and table["Acción"].iloc[0] == "Cambio de estado de un ticket",
      "nombra las acciones en español, de la más nueva a la más antigua")
admin_user = backend.by_email(ADMIN)
check(f"{admin_user['first_name']} {admin_user['last_name']}".strip() in set(table["Administrador"]),
      "muestra el nombre del administrador")
check(f"Contenido #{cid}" in set(table["Sobre"]), "indica sobre qué objeto se hizo")

at.selectbox(key="audit_action").select("Contenido ocultado").run()
table = at.dataframe[0].value
check(calls("GET", "/admin/audit-log/?action=hide_professional_content") and set(table["Acción"]) == {"Contenido ocultado"},
      "filtra por acción")
# Fechas (AppTest no puede escribir en un date_input vacío: se entregan por session_state)
at = new_app(front, ADMIN, admin_navigation="Trazabilidad", audit_from=date(2099, 1, 1))
check(calls("GET", "/admin/audit-log/?from=2099-01-01") and "Sin registros" in md(at), "filtra por fecha (sin registros)")
at = new_app(front, ADMIN, admin_navigation="Trazabilidad", audit_from=date(2099, 1, 1), audit_to=date(2098, 1, 1))
check("posterior" in texts(at), "avisa si «Desde» es posterior a «Hasta»")
today = date.today().isoformat()
at = new_app(front, ADMIN, admin_navigation="Trazabilidad", audit_from=date.today(), audit_to=date.today())
check(calls("GET", f"/admin/audit-log/?from={today}&to={today}") and len(at.dataframe[0].value) > 0,
      "con «Desde» y «Hasta» de hoy muestra lo de hoy")

# Paginación
at = admin("Trazabilidad")
for i in range(25):
    backend._audit("view_verification_document", ADMIN_ID, "ProfessionalProfile", 1, f"Consulta {i}")
at = admin("Trazabilidad")
check("Página 1 de" in md(at) and len(at.dataframe[0].value) == 20, "pagina de a 20 registros")
at.button(key="_audit_page_next").click().run()
check(not at.exception and calls("GET", "/admin/audit-log/?page=2&page_size=20"), "«Siguiente» pide la página 2")

terminar()
