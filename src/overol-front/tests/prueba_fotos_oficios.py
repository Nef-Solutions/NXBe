"""Fotos de trabajos (GET/POST/DELETE /professionals/me/work-photos/, máximo 3), edición de
oficios con especialidades que reemplazan (incluido [] en un PATCH aparte), certificación por
oficio (validación previa y error 400 del backend) y perfil público con fotos y certificaciones."""

import os

from comun import backend, calls, check, errors, md, new_app, preparar, terminar, texts, toasts

front = preparar()

from streamlit.delta_generator import DeltaGenerator  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

PRO, PENDING, CLIENTE = "profesional1@demo.overol.cl", "pendiente@demo.overol.cl", "cliente1@demo.overol.cl"
pro = backend.professional(PRO)
BACKEND = "http://backend-simulado.invalid"


class Upload:
    def __init__(self, name, data, kind):
        self.name, self._data, self.type = name, data, kind

    def getvalue(self):
        return self._data


uploads = {}
# AppTest no sube archivos: el selector devuelve el archivo preparado para su key
DeltaGenerator.file_uploader = lambda self, label, key=None, **_: uploads.get(key)
# st.file_uploader queda atado al importar Streamlit: se reemplaza también en el módulo
import streamlit  # noqa: E402

streamlit.file_uploader = lambda label, key=None, **_: uploads.get(key)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
JPG = b"\xff\xd8\xff" + b"0" * 100
PDF = b"%PDF-1.4\n" + b"0" * 100 + b"\n%%EOF"


def profile(email=PRO):
    return new_app(front, email, professional_navigation="Mi perfil")


def spec_id(name):
    return next(s for s, (n, _) in backend.specialties.items() if n == name)


def last_body(method, prefix):
    found = calls(method, prefix)
    return found[-1][2] if found else None


# ================= Oficios: especialidades que reemplazan =================
tid = pro["trades"][0]["id"]
at = profile()
check(not at.exception and at.multiselect(key=f"trade_specs_{tid}").value == ["Fugas de agua", "Calefont y termo"],
      "las especialidades actuales vienen marcadas (del perfil público)")

at.multiselect(key=f"trade_specs_{tid}").unselect("Calefont y termo")
at.button(key=f"trade_save_{tid}").click().run()
body = last_body("PATCH", f"/professionals/me/trades/{tid}/")
check(body == {"years_experience": 8, "description": "", "specialties": [spec_id("Fugas de agua")]}
      and pro["trades"][0]["specialties"] == ["Fugas de agua"], "quitar una: PATCH con la lista que reemplaza")

at = profile()
at.multiselect(key=f"trade_specs_{tid}").unselect("Fugas de agua").run()
check("Sin especialidades no recibirás solicitudes" in texts(at), "sin ninguna: avisa que no recibirá solicitudes")
before = len(calls("PATCH", f"/professionals/me/trades/{tid}/"))
at.button(key=f"trade_save_{tid}").click().run()
patches = calls("PATCH", f"/professionals/me/trades/{tid}/")[before:]
check(len(patches) == 2 and "specialties" not in patches[0][2] and patches[1][2] == {"specialties": []}
      and pro["trades"][0]["specialties"] == [], "quitarlas todas: [] va en un PATCH JSON aparte")
pro["trades"][0]["specialties"] = ["Fugas de agua", "Calefont y termo"]

at = profile()
backend.specialties[999] = ("Cableado", 2)  # especialidad de otro oficio
result = backend._change_trade(backend.by_email(PRO), tid, "PATCH", {"specialties": [999]})
check(result.status_code == 400 and "pertenecer al oficio" in str(result.json()),
      "el simulado rechaza especialidades de otro oficio (como el backend)")
del backend.specialties[999]

# Profesional que aún no está en el catálogo: no se conocen sus especialidades actuales
ptid = backend.professional(PENDING)["trades"][0]["id"]
at = profile(PENDING)
check("no podemos mostrarte tus especialidades actuales" in texts(at)
      and any(c.key == f"trade_clear_{ptid}" for c in at.checkbox), "fuera del catálogo: lo explica y ofrece quitarlas todas")
before = len(calls("PATCH", f"/professionals/me/trades/{ptid}/"))
at.button(key=f"trade_save_{ptid}").click().run()
patches = calls("PATCH", f"/professionals/me/trades/{ptid}/")[before:]
check(len(patches) == 1 and "specialties" not in patches[0][2], "campo vacío: conserva las especialidades (no envía el campo)")

# ================= Certificación por oficio =================
at = profile()
uploads[f"trade_cert_{tid}"] = Upload("titulo.docx", b"PK" + b"0" * 50, "application/msword")
at.button(key=f"trade_save_{tid}").click().run()
check("debe ser PDF, JPG o PNG" in errors(at) and not pro["trades"][0].get("certification"),
      "formato no permitido: no se envía")
uploads[f"trade_cert_{tid}"] = Upload("titulo.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024), "application/pdf")
at.button(key=f"trade_save_{tid}").click().run()
check("supera 5 MB" in errors(at), "más de 5 MB: no se envía")
uploads[f"trade_cert_{tid}"] = Upload("titulo.pdf", b"%PDF-1.4 sin cierre", "application/pdf")
at.button(key=f"trade_save_{tid}").click().run()
check("El archivo no es un PDF válido." in errors(at) and not pro["trades"][0].get("certification"),
      "PDF inválido: muestra tal cual el 400 del backend")
uploads[f"trade_cert_{tid}"] = Upload("titulo.pdf", PDF, "application/pdf")
at.button(key=f"trade_save_{tid}").click().run()
check(pro["trades"][0].get("certification") == "/media/certifications/titulo.pdf" and "actualizado" in toasts(at),
      "certificación válida: se sube por multipart")
uploads.clear()
at = profile()
check(f"{BACKEND}/media/certifications/titulo.pdf" in md(at) and "pendiente de revisión" in md(at),
      "la pestaña Oficios muestra la certificación con URL completa")

# ================= Fotos de trabajos =================
at = profile()
check(not at.exception and calls("GET", "/professionals/me/work-photos/") and "0 de 3 fotos" in md(at)
      and "Aún no subes fotos" in md(at), "sin fotos: contador 0 de 3 y estado vacío")

at.button(key="work_photo_send").click().run()
check("Elige una foto" in texts(at), "subir sin elegir: avisa")
uploads["work_photo_file_0"] = Upload("baño.png", JPG, "image/png")
at.button(key="work_photo_send").click().run()
check("no parece un PNG válido" in errors(at) and not pro.get("work_photos"), "contenido que no coincide: no se envía")
uploads["work_photo_file_0"] = Upload("baño.gif", b"GIF89a", "image/gif")
at.button(key="work_photo_send").click().run()
check("debe ser JPG o PNG" in errors(at), "formato no permitido: no se envía")

for n, name in enumerate(("baño.png", "cocina.jpg", "terraza.png")):
    uploads[f"work_photo_file_{n}"] = Upload(name, PNG if name.endswith(".png") else JPG, "image/png")
    at.button(key="work_photo_send").click().run()
check(len(pro["work_photos"]) == 3 and "Foto subida" in toasts(at), "sube tres fotos (POST multipart, campo image)")
at = profile()
check("3 de 3 fotos" in md(at) and "Llegaste al máximo de 3 fotos" in texts(at)
      and not any(b.key == "work_photo_send" for b in at.button), "con 3: contador lleno y sin botón de subida")
# 3 en «Fotos de trabajos» y 3 en la pestaña «Vista pública» (la galería del perfil)
check(md(at).count(f'src="{BACKEND}/media/professional-work/') == 6, "miniaturas con la URL completa del backend")

# Cuarta foto: la pantalla mostraba 2 y otro dispositivo sube la tercera justo antes del envío
removed = pro["work_photos"].pop()
at = profile()
check("2 de 3 fotos" in md(at), "tras quitar una: 2 de 3")
original_upload = backend._upload_photo


def otra_sesion_sube_antes(user, body):
    if removed not in pro["work_photos"]:
        pro["work_photos"].append(removed)
    return original_upload(user, body)


backend._upload_photo = otra_sesion_sube_antes
uploads["work_photo_file_0"] = Upload("extra.png", PNG, "image/png")  # sesión nueva: key 0
at.button(key="work_photo_send").click().run()
backend._upload_photo = original_upload
check("Solo puedes subir hasta 3 fotos de trabajos realizados." in errors(at) and len(pro["work_photos"]) == 3,
      "la cuarta foto: muestra el 400 del backend")

pid_foto = pro["work_photos"][0]["id"]
at = profile()
at.button(key=f"work_photo_del_{pid_foto}").click().run()
check(calls("DELETE", f"/professionals/me/work-photos/{pid_foto}/") and len(pro["work_photos"]) == 2
      and "Foto eliminada" in toasts(at) and "2 de 3 fotos" in md(at), "elimina una foto (DELETE 204) y libera el cupo")
uploads.clear()

# ================= Perfil público con fotos y certificaciones =================
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pro["id"])
check(not at.exception and "Trabajos realizados" in md(at)
      and md(at).count(f'src="{BACKEND}/media/professional-work/') == 2, "cliente: galería con las fotos")
check("Certificación de Gasfitería" in md(at) and any((b.key or "").startswith(f"cert_view_{pro['id']}_") for b in at.button),
      "cliente: certificación del oficio con botón para verla en la misma página")

anon = AppTest.from_file(os.path.join(front, "app.py"), default_timeout=60)
anon.query_params["profesional"] = str(pro["id"])
anon.run()
check(not anon.exception and "Trabajos realizados" not in md(anon) and "Ver certificación" not in md(anon)
      and "titulo.pdf" not in md(anon) and "Certificaciones de sus oficios" in md(anon),
      "visitante: no ve fotos ni certificaciones; se le invita a registrarse")

other = backend.professional("profesional2@demo.overol.cl")["id"]
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=other)
check(not at.exception and "Trabajos realizados" not in md(at) and "Certificaciones" not in md(at),
      "sin fotos ni certificaciones: esas secciones no aparecen")

terminar()
