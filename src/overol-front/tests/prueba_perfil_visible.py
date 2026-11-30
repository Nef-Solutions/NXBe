"""Nombre y horario visibles en el catálogo.

El catálogo se pide con el token de la sesión: el backend solo entrega nombre, foto,
cobertura y horario a clientes, administradores y al propio profesional. Sin token, un
cliente conectado se veía como visitante («None None», «Sin cobertura definida» y sin
horario). La caché del catálogo se separa por usuario para no mostrarle a un visitante lo
que vio un cliente."""

import os

from comun import backend, calls, check, md, new_app, preparar, terminar

front = preparar()

from streamlit.testing.v1 import AppTest  # noqa: E402

PRO, CLIENTE = "profesional1@demo.overol.cl", "cliente1@demo.overol.cl"
user_pro = backend.by_email(PRO)
pro = backend.professional(PRO)
NOMBRE = f"{user_pro['first_name']} {user_pro['last_name']}"


def visitor():
    at = AppTest.from_file(os.path.join(front, "app.py"), default_timeout=60)
    return at.run()


# ================= Cliente con sesión =================
at = new_app(front, CLIENTE, client_navigation="Inicio")
catalog_calls = [c for c in backend.calls if c[1].startswith("/catalog/professionals/")]
check(not at.exception and NOMBRE in md(at) and "None None" not in md(at),
      "cliente: la tarjeta del inicio muestra el nombre del profesional")
check(", ".join(pro["coverage_communes"][:1]) in md(at) and "Sin cobertura definida" not in md(at),
      "cliente: la tarjeta muestra la cobertura")

at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pro["id"])
check(not at.exception and NOMBRE in md(at) and "None" not in md(at).replace("None;", ""),
      "cliente: el perfil muestra el nombre")
check("No informado" not in md(at) and pro["work_start"][:5] in md(at),
      "cliente: el perfil muestra el horario de atención")

# ================= Visitante: anónimo y sin datos ajenos en caché =================
at = visitor()
check(not at.exception and NOMBRE not in md(at) and f"Profesional #{pro['id']}" in md(at),
      "visitante: no ve el nombre (aunque un cliente acaba de verlo: la caché es por usuario)")
check("Visible al iniciar sesión" in md(at) and "Sin cobertura definida" not in md(at),
      "visitante: la cobertura dice que se ve al iniciar sesión, no que no existe")

# ================= El profesional edita su horario =================
at = new_app(front, PRO, professional_navigation="Cobertura")
at.multiselect(key="cov_days").set_value(["Lun", "Mar", "Sáb"])
at.selectbox(key="cov_start").set_value("10:00")
at.selectbox(key="cov_end").set_value("17:00")
at.button(key="save_coverage").click().run()
body = calls("PATCH", "/professionals/me/availability/")[-1][2]
check(body["work_days"] == ["Lunes", "Martes", "Sábado"] and body["work_start"] == "10:00"
      and body["work_end"] == "17:00", "guarda días y horario (PATCH availability)")

at = new_app(front, PRO, professional_navigation="Mi perfil")
check(not at.exception and "10:00 a 17:00" in md(at) and NOMBRE in md(at),
      "vista pública del propio profesional: muestra su nombre y el horario nuevo")
check('dpill dpill-on">Sáb' in md(at) and 'dpill dpill-on">Mié' not in md(at),
      "vista pública: marca los días guardados")

at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pro["id"])
check("10:00 a 17:00" in md(at), "cliente: ve el horario nuevo de inmediato (la caché se limpió al guardar)")

terminar()
