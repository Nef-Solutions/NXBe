"""Tarifa de visita (con la advertencia de pago particular), foto personal del cliente y del
profesional (PUT/DELETE /auth/me/photo/), reemplazo de fotos de trabajos (PUT
/professionals/me/work-photos/{id}/) y certificaciones en el perfil público."""

from comun import backend, calls, check, errors, md, new_app, preparar, terminar, texts, toasts

front = preparar()

from streamlit.delta_generator import DeltaGenerator  # noqa: E402

PRO, CLIENTE = "profesional1@demo.overol.cl", "cliente1@demo.overol.cl"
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
import streamlit  # noqa: E402

streamlit.file_uploader = lambda label, key=None, **_: uploads.get(key)
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100
JPG = b"\xff\xd8\xff" + b"0" * 100

from io import BytesIO  # noqa: E402

from PIL import Image  # noqa: E402


def real_image(fmt="PNG", size=(300, 450)):
    """Foto vertical de verdad: mitad superior roja y mitad inferior azul."""
    image = Image.new("RGB", size, "red")
    image.paste(Image.new("RGB", (size[0], size[1] // 2), "blue"), (0, size[1] // 2))
    out = BytesIO()
    image.save(out, format=fmt)
    return out.getvalue()


RETRATO_PNG, RETRATO_JPG = real_image("PNG"), real_image("JPEG")

# Lo que recibe el backend simulado en cada PUT /auth/me/photo/
sent_photos = []
_original_put_photo = backend._put_profile_photo


def _record_put_photo(user, body):
    sent_photos.append((backend._files or {}).get("photo"))
    return _original_put_photo(user, body)


backend._put_profile_photo = _record_put_photo


def profile(email=PRO):
    return new_app(front, email, professional_navigation="Mi perfil")


# ================= Tarifa de visita =================
at = profile()
check(not at.exception and "se paga de forma particular" in texts(at) and "no dentro de la página" in texts(at),
      "pestaña Tarifa: muestra la advertencia de pago particular")

before = len(calls("PATCH", "/auth/me/"))
at.number_input(key="fee_editor_value").set_value(18000)
at.button(key="FormSubmitter:visit_fee_form-Guardar tarifa").click().run()
check("Confirma que entiendes" in errors(at) and len(calls("PATCH", "/auth/me/")) == before,
      "sin aceptar la advertencia: no guarda")

at.number_input(key="fee_editor_value").set_value(18000)
at.checkbox(key="fee_editor_ack").check()
at.button(key="FormSubmitter:visit_fee_form-Guardar tarifa").click().run()
patch = calls("PATCH", "/auth/me/")[-1][2]
check(patch == {"visit_fee": 18000} and int(pro["visit_fee"]) == 18000 and "Tarifa de visita actualizada" in toasts(at),
      "guarda la tarifa en CLP (PATCH /auth/me/ con visit_fee)")

result = backend._patch_me(backend.by_email(PRO), {"visit_fee": -1})
check(result.status_code == 400, "el simulado rechaza tarifas negativas (como el backend)")

at = new_app(front, PRO, professional_navigation="Cobertura")
check(not at.exception and "se paga de forma particular" in texts(at), "Cobertura: también advierte junto a la tarifa")

# ================= Foto personal del profesional =================
at = profile()
check(any(b.key == "profile_photo_save" for b in at.button), "datos personales: ofrece subir foto")
at.button(key="profile_photo_save").click().run()
check("Elige una foto" in texts(at), "guardar sin elegir: avisa")

uploads["profile_photo_file_0"] = Upload("yo.gif", b"GIF89a", "image/gif")
at.button(key="profile_photo_save").click().run()
check("debe ser JPG o PNG" in errors(at) and not backend.by_email(PRO).get("profile_photo"),
      "formato no permitido: no se envía")

uploads["profile_photo_file_0"] = Upload("yo.png", JPG, "image/png")
at.button(key="profile_photo_save").click().run()
check("no parece una imagen PNG válida" in errors(at), "contenido que no coincide con la extensión: no se envía")

uploads["profile_photo_file_0"] = Upload("yo.png", PNG, "image/png")
at.button(key="profile_photo_save").click().run()
check("no es una imagen JPG o PNG válida" in errors(at) and not backend.by_email(PRO).get("profile_photo"),
      "firma correcta pero imagen dañada: no se envía")

at = profile()
uploads["profile_photo_file_0"] = Upload("yo.png", RETRATO_PNG, "image/png")
at.run()
check(any(s.key == "profile_photo_zoom_0" for s in at.slider) and any(s.key == "profile_photo_x_0" for s in at.slider)
      and 'src="data:image/jpeg;base64,' in md(at) and "Vista previa" in texts(at),
      "al elegir la foto: controles para acercar y mover, con vista previa en el círculo")
at.slider(key="profile_photo_zoom_0").set_value(2.0)
at.slider(key="profile_photo_y_0").set_value(100)
at.button(key="profile_photo_save").click().run()
name, data, kind = sent_photos[-1]
with Image.open(BytesIO(data)) as sent:
    sent_size, sent_format = sent.size, sent.format
    pixel = sent.convert("RGB").getpixel((256, 256))
check(name == "yo.jpg" and kind == "image/jpeg" and sent_format == "JPEG" and sent_size == (512, 512),
      "envía la foto recortada: cuadrada (512×512) en JPEG, para que llene el círculo")
check(pixel[2] > 200 and pixel[0] < 60, "acercar y mover hacia abajo: el recorte queda en la parte inferior (azul)")
check(calls("PUT", "/auth/me/photo/") and backend.by_email(PRO).get("profile_photo") == "/media/profiles/yo.jpg"
      and "Foto de perfil actualizada" in toasts(at), "sube la foto (PUT multipart, campo photo)")
uploads.clear()

at = profile()
check(f'src="{BACKEND}/media/profiles/yo.jpg"' in md(at), "la cabecera del perfil muestra la foto")

at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pro["id"])
check(not at.exception and f'src="{BACKEND}/media/profiles/yo.jpg"' in md(at),
      "perfil público: el cliente ve la foto del profesional")

at = profile()
at.button(key="profile_photo_delete").click().run()
check(calls("DELETE", "/auth/me/photo/") and not backend.by_email(PRO).get("profile_photo")
      and "Foto de perfil eliminada" in toasts(at), "quita la foto (DELETE 204)")

# ================= Foto personal del cliente =================
at = new_app(front, CLIENTE, client_navigation="Mi perfil")
uploads["profile_photo_file_0"] = Upload("cliente.jpg", RETRATO_JPG, "image/jpeg")
at.button(key="profile_photo_save").click().run()
check(not at.exception and backend.by_email(CLIENTE).get("profile_photo") == "/media/profiles/cliente.jpg",
      "el cliente también sube su foto")
uploads.clear()

VID = backend.add_visit(CLIENTE, PRO)
at = new_app(front, PRO, professional_navigation="Solicitudes")
check(not at.exception and f'src="{BACKEND}/media/profiles/cliente.jpg"' in md(at),
      "el profesional ve la foto del cliente en la solicitud")

# ================= Reemplazar fotos de trabajos =================
pro["work_photos"] = []
for name in ("uno.png", "dos.png", "tres.png"):
    backend._files = {"image": (name, PNG, "image/png")}
    backend._upload_photo(backend.by_email(PRO), {})
backend._files = None
first = pro["work_photos"][0]["id"]

at = profile()
check("Usa «Cambiar» para reemplazar una" in texts(at), "con 3 fotos: indica que puede cambiarlas")
uploads[f"work_photo_replace_file_{first}_0"] = Upload("nueva.gif", b"GIF89a", "image/gif")
at.button(key=f"work_photo_replace_{first}").click().run()
check("debe ser JPG o PNG" in errors(at) and pro["work_photos"][0]["image"].endswith("uno.png"),
      "reemplazo con formato inválido: no se envía")

uploads[f"work_photo_replace_file_{first}_0"] = Upload("nueva.png", PNG, "image/png")
at.button(key=f"work_photo_replace_{first}").click().run()
check(calls("PUT", f"/professionals/me/work-photos/{first}/") and len(pro["work_photos"]) == 3
      and pro["work_photos"][0]["image"] == "/media/professional-work/nueva.png" and "Foto 1 actualizada" in toasts(at),
      "reemplaza la foto 1 (PUT) sin ocupar un cupo nuevo")
uploads.clear()

# ================= Certificaciones en la vista pública =================
pro["trades"][0]["certification"] = "/media/certifications/sec.pdf"
at = new_app(front, CLIENTE, client_navigation="Buscar profesionales", _client_prev_menu="Buscar profesionales",
             selected_professional=pro["id"])
check("Certificaciones" in md(at) and any((b.key or "") == f"cert_view_{pro['id']}_0" for b in at.button)
      and 'href="' + f"{BACKEND}/media/certifications/sec.pdf" not in md(at),
      "perfil público: lista las certificaciones con un botón para verlas en la misma página")
at.button(key=f"cert_view_{pro['id']}_0").click().run()
check(not at.exception and "Certificación de" in md(at), "«Ver» abre la certificación en una ventana de la página")
check("se paga directamente al profesional" in md(at), "perfil público: la tarifa recuerda que se paga al profesional")

at = profile()
check("Certificación de Gasfitería" in md(at), "vista pública del propio profesional: también muestra sus certificaciones")

terminar()
