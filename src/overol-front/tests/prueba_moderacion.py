"""Moderación de comentarios del administrador (GET /admin/ratings/): ve lo que escriben clientes
y profesionales al calificarse, con alertas de mal trato, puede ocultar un comentario y sancionar
a quien lo escribió (POST /auth/admin/accounts/{id}/status/)."""

from comun import backend, calls, check, md, new_app, preparar, terminar, texts, toasts

front = preparar()

CLIENTE, PRO, ADMIN = "cliente1@demo.overol.cl", "profesional1@demo.overol.cl", "admin@demo.overol.cl"
CID, PID = backend.by_email(CLIENTE)["id"], backend.by_email(PRO)["id"]

VID = backend.add_visit(CLIENTE, PRO, status="COMPLETED")
backend._rate(backend.by_email(CLIENTE), {"visit": VID, "quality": 2, "punctuality": 3, "treatment": 4,
                                          "comment": "El maestro es un inútil y un ladrón"})
RUDE = backend.ratings[-1]["id"]
backend._rate(backend.by_email(PRO), {"visit": VID, "quality": 5, "punctuality": 5, "treatment": 5,
                                      "comment": "Cliente muy amable y puntual"})
KIND = backend.ratings[-1]["id"]


def admin():
    return new_app(front, ADMIN, admin_navigation="Moderación")


# ---------- Por defecto: solo lo que requiere revisión ----------
at = admin()
page = md(at)
check(not at.exception and calls("GET", "/admin/ratings/?review=true&page=1&page_size=10")
      and "El maestro es un inútil" in page and "Cliente muy amable" not in page,
      "«Requieren revisión» muestra el comentario ofensivo y no el amable")
check("(Cliente)" in page and "(Profesional)" in page and "inutil" in texts(at) and "ladron" in texts(at),
      "muestra quién escribe y a quién, y las palabras de alerta")

# ---------- Filtros ----------
at.radio(key="moderation_scope").set_value("Todos").run()
check("Cliente muy amable" in md(at) and "El maestro es un inútil" in md(at), "«Todos» muestra también los comentarios normales")
at.selectbox(key="moderation_author").select("Profesionales (sobre clientes)").run()
check("Cliente muy amable" in md(at) and "El maestro es un inútil" not in md(at), "filtra por quién escribe")
at.selectbox(key="moderation_author").select("Todos").run()
at.text_input(key="moderation_q").input("ladrón").run()
check("El maestro es un inútil" in md(at) and "Cliente muy amable" not in md(at), "busca en el texto de los comentarios")

# ---------- Ocultar y volver a mostrar ----------
at = admin()
at.button(key=f"moderation_hide_{RUDE}").click().run()
rating = next(r for r in backend.ratings if r["id"] == RUDE)
check(not at.exception and rating["is_visible"] is False and "ocultado" in toasts(at)
      and any(b.key == f"moderation_show_{RUDE}" for b in at.button), "oculta el comentario")
at.button(key=f"moderation_show_{RUDE}").click().run()
check(rating["is_visible"] is True, "lo vuelve a mostrar")

# ---------- Sancionar a quien escribió ----------
at = admin()
at.checkbox(key=f"moderation_confirm_{RUDE}").uncheck()
at.button(key=f"moderation_apply_{RUDE}").click().run()
check(backend.users[CID]["account_status"] == "ACTIVE" and "confirmación" in texts(at), "sin confirmar no sanciona")
at.selectbox(key=f"moderation_status_{RUDE}").set_value("SUSPENDED")
at.checkbox(key=f"moderation_confirm_{RUDE}").check()
at.button(key=f"moderation_apply_{RUDE}").click().run()
check(not at.exception and backend.users[CID]["account_status"] == "SUSPENDED" and "suspendida" in toasts(at),
      "suspende la cuenta del cliente que escribió el comentario")
check("Cuenta suspendida" in md(at) + texts(at), "la tarjeta muestra el nuevo estado de la cuenta")
check(backend.users[PID]["account_status"] == "ACTIVE", "el profesional afectado no se toca")

# ---------- Solo el administrador ----------
at = new_app(front, CLIENTE)
check(not any("Moderación" in (b.label or "") for b in at.sidebar.button), "el cliente no tiene «Moderación»")

terminar()
