"""Genera los archivos del logo de Overol en assets/ a partir del diseño de la marca:
casa blanca de línea, «Overol» en azul marino (negrita cursiva) y el lema, sobre el ámbar
de la página (mismos colores que style.css).

Salida:
  assets/overol-logo.png         logo sobre el ámbar de la marca (esquinas redondeadas)
  assets/overol-logo-claro.png   logo sin fondo (casa ámbar), para superficies claras
  assets/overol-logo-web.png     copia de 560 px del logo amarillo, la que usa la página
  assets/overol-icono.png        ícono cuadrado para la pestaña del navegador (casa + «O»)

Uso (desde src/overol-front):  python scripts/generar_logo.py
Necesita Pillow y las fuentes de Windows Arial Black y Segoe UI (o rutas en las variables).
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_TITLE = r"C:\Windows\Fonts\ariblk.ttf"
FONT_TAGLINE = r"C:\Windows\Fonts\segoeuib.ttf"

# Colores de la página (style.css): ámbar de seguridad + azules marinos de obra
YELLOW = (245, 158, 11, 255)   # --amber-500 (fondo del logo)
NAVY = (11, 27, 51, 255)       # --navy-900 («Overol»)
HOUSE = (255, 255, 255, 255)   # blanco (la casa resalta sobre el ámbar, como en el menú)
TAG_INK = (18, 41, 74, 255)    # --navy-800 (lema)

# Lienzo de diseño (unidades del dibujo original 234×118 recortado) y escala de render
W, H = 190, 106
S = 12            # se dibuja a 12x y se reduce: bordes suaves
OUT_W = 1200      # ancho final de los PNG del logo


def _italic_text(text, font, fill, skew=0.22, pad=40):
    """Texto en una capa propia, inclinado hacia la derecha (como el «Overol» original)."""
    left, top, right, bottom = font.getbbox(text)
    w, h = right - left + pad * 2, bottom - top + pad * 2
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((pad - left, pad - top), text, font=font, fill=fill)
    extra = int(h * skew)
    return layer.transform(
        (w + extra, h), Image.AFFINE, (1, skew, -extra, 0, 1, 0),
        resample=Image.BICUBIC,
    ), pad


def _draw_house(draw, sw, color=HOUSE):
    """Casa de línea: pared izquierda, techo, chimenea y alero que sigue hacia la derecha."""
    pts = [(14, 94), (14, 52), (54, 10), (84, 36), (84, 20), (96, 20), (96, 40), (150, 40)]
    pts = [(x * S, y * S) for x, y in pts]
    draw.line(pts, fill=color, width=int(sw * S), joint="curve")
    r = sw * S / 2  # remates rectos: solo un cuadrado en cada punta
    for (x, y) in (pts[0], pts[-1]):
        draw.rectangle((x - r, y - r, x + r, y + r), fill=color)


def _paste_at(canvas, layer, x, y):
    """Pega `layer` de modo que lo dibujado (sin el margen transparente) empiece en x, y."""
    left, top, _, _ = layer.getbbox()
    canvas.alpha_composite(layer, (int(x - left), int(y - top)))


def draw_logo(background=True, house=None):
    img = Image.new("RGBA", (W * S, H * S), YELLOW if background else (0, 0, 0, 0))
    _draw_house(ImageDraw.Draw(img), sw=7.5, color=house or HOUSE)

    # «Overol» derecho (solo la cursiva de la letra), entero bajo el alero y dentro de la casa
    word, _ = _italic_text("Overol", ImageFont.truetype(FONT_TITLE, int(34 * S)), NAVY)
    _paste_at(img, word, 27 * S, 50 * S)

    tag = Image.new("RGBA", (W * S, 20 * S), (0, 0, 0, 0))
    ImageDraw.Draw(tag).text((0, 0), "Tu hogar en buenas manos",
                             font=ImageFont.truetype(FONT_TAGLINE, int(10 * S)), fill=TAG_INK)
    _paste_at(img, tag, 29 * S, 82 * S)

    if background:
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1),
                                               radius=10 * S, fill=255)
        img.putalpha(mask)
    return img.resize((OUT_W, round(OUT_W * H / W)), Image.LANCZOS)


def draw_icon(size=256):
    """Ícono cuadrado: casa blanca con una «O» marina, sobre ámbar redondeado."""
    n = 100
    img = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n * S - 1, n * S - 1), radius=22 * S, fill=YELLOW)
    sw = 9 * S
    pts = [(20, 86), (20, 48), (50, 18), (80, 48), (80, 86)]
    d.line([(x * S, y * S) for x, y in pts], fill=HOUSE, width=sw, joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.rectangle((x * S - sw / 2, y * S - sw / 2, x * S + sw / 2, y * S + sw / 2), fill=HOUSE)
    o, pad = _italic_text("O", ImageFont.truetype(FONT_TITLE, 46 * S), NAVY)
    img.alpha_composite(o, (int(50 * S - o.width / 2), int(66 * S - o.height / 2)))
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    ASSETS.mkdir(exist_ok=True)
    draw_logo(True).save(ASSETS / "overol-logo.png", optimize=True)
    draw_logo(False, house=(217, 119, 6, 255)).save(ASSETS / "overol-logo-claro.png", optimize=True)
    # Versión liviana que la página incrusta en el HTML (sirve hasta ~280 px de ancho en pantallas 2x)
    logo = draw_logo(True)
    web = logo.resize((560, round(560 * logo.height / logo.width)), Image.LANCZOS)
    web.quantize(48, method=Image.FASTOCTREE).save(ASSETS / "overol-logo-web.png", optimize=True)
    draw_icon().save(ASSETS / "overol-icono.png", optimize=True)
    print("Listo:", *(p.name for p in sorted(ASSETS.glob("overol-*.png"))))
