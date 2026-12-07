"""Genera el código QR de la página publicada de Overol, con los colores de la marca.

Salida:
  assets/overol-qr.png          QR con el ícono de Overol al centro y la dirección abajo (para afiches)
  assets/overol-qr-simple.png   QR solo, sin ícono (el más fácil de leer, para tamaños chicos)

Uso (desde src/overol-front):  pip install segno  y luego  python scripts/generar_qr.py
El QR usa corrección de errores alta (H, 30 %), así que el ícono del centro no impide leerlo.
"""

import io
from pathlib import Path

import segno
from PIL import Image, ImageDraw, ImageFont

URL = "https://overol-page.streamlit.app/"
ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_BOLD = r"C:\Windows\Fonts\segoeuib.ttf"

NAVY = "#0B1B33"     # --navy-900 de style.css
AMBER = "#F59E0B"    # --amber-500
WHITE = "#FFFFFF"


def qr_image(scale):
    qr = segno.make(URL, error="h", micro=False)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=scale, border=4, dark=NAVY, light=WHITE)
    buf.seek(0)
    return Image.open(buf).convert("RGBA")


def branded():
    code = qr_image(scale=24)
    size = code.width
    # Ícono al centro: ~20 % del ancho, con un margen blanco para que no se confunda con los módulos
    icon_w = int(size * 0.20)
    icon = Image.open(ASSETS / "overol-icono.png").convert("RGBA").resize((icon_w, icon_w), Image.LANCZOS)
    pad = int(icon_w * 0.10)
    plate = Image.new("RGBA", (icon_w + pad * 2, icon_w + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(plate).rounded_rectangle((0, 0, plate.width - 1, plate.height - 1),
                                            radius=int(plate.width * 0.22), fill=WHITE)
    plate.alpha_composite(icon, (pad, pad))
    code.alpha_composite(plate, ((size - plate.width) // 2, (size - plate.height) // 2))

    # Tarjeta: QR + franja ámbar con la invitación y la dirección
    band = int(size * 0.22)
    card = Image.new("RGBA", (size, size + band), WHITE)
    card.alpha_composite(code, (0, 0))
    d = ImageDraw.Draw(card)
    d.rectangle((0, size, size, size + band), fill=AMBER)
    title = ImageFont.truetype(FONT_BOLD, int(band * 0.30))
    small = ImageFont.truetype(FONT_BOLD, int(band * 0.20))
    d.text((size / 2, size + band * 0.36), "Escanea y entra a Overol", font=title, fill=NAVY, anchor="mm")
    d.text((size / 2, size + band * 0.72), "overol-page.streamlit.app", font=small, fill=NAVY, anchor="mm")
    return card


if __name__ == "__main__":
    branded().convert("RGB").save(ASSETS / "overol-qr.png", optimize=True)
    qr_image(scale=24).convert("RGB").save(ASSETS / "overol-qr-simple.png", optimize=True)
    print("Listo: overol-qr.png, overol-qr-simple.png ->", URL)
