"""Genera los archivos del logo de Overol en assets/ a partir del diseño de la marca:
casa celeste de línea, «Overol» en azul (negrita inclinada) y el lema en arco.

Salida:
  assets/overol-logo.png         logo sobre el amarillo de la marca (esquinas redondeadas)
  assets/overol-logo-claro.png   logo sin fondo, para superficies claras
  assets/overol-logo-web.png     copia de 560 px del logo amarillo, la que usa la página
  assets/overol-icono.png        ícono cuadrado para la pestaña del navegador (casa + «O»)

Uso (desde src/overol-front):  python scripts/generar_logo.py
Necesita Pillow y las fuentes de Windows Arial Black y Segoe UI (o rutas en las variables).
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_TITLE = r"C:\Windows\Fonts\ariblk.ttf"
FONT_TAGLINE = r"C:\Windows\Fonts\segoeui.ttf"

YELLOW = (248, 207, 64, 255)
NAVY = (24, 51, 130, 255)
HOUSE = (84, 146, 172, 255)
TAG_INK = (44, 40, 32, 255)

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


def _draw_house(draw, sw):
    """Casa de línea: pared izquierda, techo, chimenea y alero que sigue hacia la derecha."""
    pts = [(14, 94), (14, 52), (54, 10), (84, 36), (84, 20), (96, 20), (96, 40), (138, 40)]
    pts = [(x * S, y * S) for x, y in pts]
    draw.line(pts, fill=HOUSE, width=int(sw * S), joint="curve")
    r = sw * S / 2  # remates rectos: solo un cuadrado en cada punta
    for (x, y) in (pts[0], pts[-1]):
        draw.rectangle((x - r, y - r, x + r, y + r), fill=HOUSE)


def _arc_text(canvas, text, font, cx, cy, radius, start_deg, end_deg, fill):
    """Escribe `text` sobre un arco (centro cx,cy) que va de start_deg a end_deg."""
    widths = [font.getlength(ch) for ch in text]
    total = sum(widths)
    span = math.radians(end_deg - start_deg)
    pos = 0.0
    for ch, w in zip(text, widths):
        mid = pos + w / 2
        ang = math.radians(start_deg) + span * (mid / total)
        x = cx + radius * math.cos(ang)
        y = cy + radius * math.sin(ang)
        rot = -(math.degrees(ang) + 90)  # la base de la letra queda tangente al arco
        left, top, right, bottom = font.getbbox(ch)
        g = Image.new("RGBA", (int(w) + 40, bottom - top + 40), (0, 0, 0, 0))
        ImageDraw.Draw(g).text((20, 20 - top), ch, font=font, fill=fill)
        g = g.rotate(rot, resample=Image.BICUBIC, expand=True)
        canvas.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))
        pos += w


def draw_logo(background=True):
    img = Image.new("RGBA", (W * S, H * S), YELLOW if background else (0, 0, 0, 0))
    _draw_house(ImageDraw.Draw(img), sw=7.5)

    title_font = ImageFont.truetype(FONT_TITLE, int(36 * S))
    word, pad = _italic_text("Overol", title_font, NAVY)
    word = word.rotate(5, resample=Image.BICUBIC, expand=True)   # sube levemente hacia la derecha
    img.alpha_composite(word, (int(24 * S - pad), int(30 * S - pad)))

    tag_font = ImageFont.truetype(FONT_TAGLINE, int(10.5 * S))
    # Arco suave: centro muy abajo, el lema sube y baja como en el original
    _arc_text(img, "Tu hogar en buenas manos", tag_font,
              cx=101 * S, cy=330 * S, radius=250 * S, start_deg=-107, end_deg=-74, fill=TAG_INK)

    if background:
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1),
                                               radius=10 * S, fill=255)
        img.putalpha(mask)
    return img.resize((OUT_W, round(OUT_W * H / W)), Image.LANCZOS)


def draw_icon(size=256):
    """Ícono cuadrado: casa celeste con una «O» azul, sobre amarillo redondeado."""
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
    draw_logo(False).save(ASSETS / "overol-logo-claro.png", optimize=True)
    # Versión liviana que la página incrusta en el HTML (sirve hasta ~280 px de ancho en pantallas 2x)
    logo = draw_logo(True)
    web = logo.resize((560, round(560 * logo.height / logo.width)), Image.LANCZOS)
    web.quantize(48, method=Image.FASTOCTREE).save(ASSETS / "overol-logo-web.png", optimize=True)
    draw_icon().save(ASSETS / "overol-icono.png", optimize=True)
    print("Listo:", *(p.name for p in sorted(ASSETS.glob("overol-*.png"))))
