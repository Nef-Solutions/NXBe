"""Admin con las listas nuevas del backend: verificaciones pendientes (GET /auth/admin/verifications/,
paginada, y detalle) con aprobar y rechazar; cuentas (GET /auth/admin/accounts/, paginada, y
detalle) con cambio de estado; errores 403 sin romper la pantalla. Y la suscripción, que el
backend solo deja contratar con la verificación aprobada (403 en otro caso)."""

from comun import backend, calls, check, errors, md, new_app, preparar, terminar, texts, toasts

front = preparar()

from streamlit.testing.v1 import AppTest  # noqa: E402

ADMIN, PRO, PENDING = "admin@demo.overol.cl", "profesional1@demo.overol.cl", "pendiente@demo.overol.cl"
BACKEND = "http://backend-simulado.invalid"


def admin(section_name):
    return new_app(front, ADMIN, admin_navigation=section_name)


def review_buttons(at):
    return [b.key for b in at.button if (b.key or "").startswith("verif_open_")]


# ================= Verificaciones pendientes =================
for n in range(12):
    backend.add_professional(f"nuevo{n}@demo.overol.cl", "Nuevo", f"Profesional {n}", f"2000000{n}-K",
                             trades=[(2, 1, ["Iluminación"])], coverage=["Ñuñoa"], status="PENDING")
pending_total = sum(1 for u in backend.users.values()
                    if u["professional"] and u["professional"]["verification_status"] == "PENDING")

at = admin("Verificación")
check(not at.exception and calls("GET", "/auth/admin/verifications/?page=1&page_size=10"),
      "pide la lista paginada (page=1, page_size=10)")
check(f"<b>{pending_total}</b> profesionales" in md(at) and len(review_buttons(at)) == 10 and "Página 1 de 2" in md(at),
      "muestra el total, 10 por página y la paginación")
at.button(key="_verif_page_next").click().run()
check(calls("GET", "/auth/admin/verifications/?page=2&page_size=10") and len(review_buttons(at)) == pending_total - 10
      and "Página 2 de 2" in md(at), "«Siguiente» trae la página 2")

pending = backend.professional(PENDING)
pending["trades"][0]["certification"] = "/media/certifications/curso.pdf"
pid = pending["id"]
at = admin("Verificación")
at.button(key=f"verif_open_{pid}").click().run()
check(calls("GET", f"/auth/admin/verifications/{pid}/") and "pendiente@demo.overol.cl" in md(at)
      and "15678901-6" in md(at) and "Gasfitería" in md(at), "«Revisar» abre el detalle (datos y oficios)")
check(f"{BACKEND}/media/certifications/curso.pdf" in md(at), "el detalle enlaza la certificación con URL completa")
check("frente falta" in texts(at), "indica qué lados de la cédula faltan")

at.button(key=f"admin_reject_{pid}").click().run()
check("Escribe el motivo del rechazo" in texts(at) and pending["verification_status"] == "PENDING", "rechazar exige motivo")
at.text_area(key=f"verif_reason_{pid}").input("La foto de la cédula no se lee")
at.button(key=f"admin_reject_{pid}").click().run()
check(pending["verification_status"] == "REJECTED" and "Profesional rechazado" in toasts(at)
      and at.session_state["verif_profile_id"] is None and len(review_buttons(at)) == 10,
      "rechaza con motivo y vuelve a la lista")

other = backend.professional("nuevo0@demo.overol.cl")
other.update(id_front="f.png", id_back="r.png")
at.button(key=f"verif_open_{other['id']}").click().run()
at.button(key=f"admin_approve_{other['id']}").click().run()
check(other["verification_status"] == "APPROVED" and "Profesional aprobado" in toasts(at), "aprueba con motivo opcional")

at = admin("Verificación")
approved = backend.professional(PRO)["id"]
at.number_input(key="verif_profile_id").set_value(approved).run()
check(not at.exception and "no está entre los pendientes" in texts(at)
      and any(b.key == f"view_doc_front_{approved}" for b in at.button),
      "un perfil que ya no está pendiente: lo avisa y deja ver la cédula")

for u in list(backend.users.values()):
    if u["email"].startswith("nuevo"):
        u["professional"]["verification_status"] = "APPROVED"
at = admin("Verificación")
check("No hay verificaciones pendientes" in md(at), "sin pendientes: estado vacío amable")

original = backend._pending_list
backend._pending_list = lambda user, query: backend_simulado_403()


def backend_simulado_403():
    from backend_simulado import Respuesta

    return Respuesta(403, {"detail": "Solo un administrador puede acceder a este recurso."})


at = admin("Verificación")
check(not at.exception and "no tiene permiso de administrador" in errors(at), "403: avisa sin romper la pantalla")
backend._pending_list = original

# ================= Cuentas =================
for n in range(20):
    backend.add_user(f"persona{n}@demo.overol.cl", "Persona", f"Número {n}", "CLIENT", f"3000000{n}-K")
total = len(backend.users)

at = admin("Usuarios")
check(not at.exception and calls("GET", "/auth/admin/accounts/?page=1&page_size=20")
      and f"<b>{total}</b> cuentas" in md(at) and len(at.dataframe[0].value) == 20 and "Página 1 de 2" in md(at),
      "lista paginada de cuentas (20 por página)")
at.button(key="_accounts_page_next").click().run()
check(calls("GET", "/auth/admin/accounts/?page=2&page_size=20") and len(at.dataframe[0].value) == total - 20,
      "«Siguiente» trae la página 2")

target = backend.by_email("persona19@demo.overol.cl")
at.selectbox(key="account_pick").select(target["id"]).run()
check(calls("GET", f"/auth/admin/accounts/{target['id']}/") and "persona19@demo.overol.cl" in md(at) and "Activa" in md(at),
      "elegir una cuenta de la página muestra su detalle")
at.selectbox(key="account_status").select("BLOCKED")
at.text_area(key="account_reason").input("Suplantación de identidad")
at.checkbox(key="account_confirm").check()
next(b for b in at.button if b.label == "Cambiar estado").click().run()
body = calls("POST", f"/auth/admin/accounts/{target['id']}/status/")[-1][2]
check(target["account_status"] == "BLOCKED" and body == {"status": "BLOCKED", "reason": "Suplantación de identidad"}
      and "Bloqueada" in toasts(at), "cambia el estado con motivo obligatorio y confirmación")

original = backend._account_list
backend._account_list = lambda user, query: backend_simulado_403()
at = admin("Usuarios")
check(not at.exception and "no tiene permiso de administrador" in errors(at), "cuentas: 403 sin romper la pantalla")
backend._account_list = original

# ================= Suscripción sin verificación aprobada =================
pending["verification_status"] = "PENDING"
at = new_app(front, PENDING, professional_navigation="Suscripción")
pay = next(b for b in at.button if b.key == "sub_pay")
check(not at.exception and pay.disabled and "todavía está en revisión" in texts(at), "pendiente: compra deshabilitada con explicación")
at.button(key="sub_go_verification").click().run()
check(at.session_state["professional_navigation"] == "Verificación", "«Ir a Verificación» abre esa sección")
check(not calls("POST", "/payments/professional-subscription/transbank/"), "no se intentó ningún pago")

result = backend._start_subscription(backend.by_email(PENDING), {})
check(result.status_code == 403 and "Debes estar verificado" in result.json()["detail"],
      "el simulado responde 403 como el backend")

# El front ve la verificación aprobada pero el backend responde 403 (p. ej., cuenta no activa)
original = backend._start_subscription
backend._start_subscription = lambda user, body: __import__("backend_simulado").Respuesta(
    403, {"detail": "La cuenta debe estar activa para contratar una suscripción."})
pro = backend.professional(PRO)
at = new_app(front, PRO, professional_navigation="Suscripción", _webpay_pending=None)
at.button(key="sub_pay").click().run()
check(not at.exception and "La cuenta debe estar activa para contratar una suscripción." in errors(at),
      "un 403 al pagar se muestra tal cual, sin romper la pantalla")
backend._start_subscription = original

terminar()
