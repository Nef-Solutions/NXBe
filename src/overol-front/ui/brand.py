"""Marca de Overol: el logo (casa blanca, «Overol» en azul marino y el lema sobre el ámbar de la página) y su ícono.

Los PNG están en assets/ y se generan con scripts/generar_logo.py. Se insertan como
<img src="data:image/png;base64,..."> porque st.markdown no sirve archivos locales.
"""

import base64
from functools import lru_cache
from pathlib import Path

TAGLINE = "Tu hogar en buenas manos"

ASSETS = Path(__file__).resolve().parent.parent / "assets"
# Ícono para la pestaña del navegador (st.set_page_config): casa con la «O» sobre ámbar
FAVICON = ASSETS / "overol-icono.png"
# Logo liviano (560 px, 9 KB) que se incrusta en la página
LOGO_WEB = ASSETS / "overol-logo-web.png"

# Ancho en píxeles CSS del logo según el lugar donde va
LOGO_WIDTHS = {"sm": 120, "md": 190, "lg": 280}


@lru_cache(maxsize=4)
def _data_uri(path):
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")


def icon_img(size=28, css="brand-icon"):
    """<img> del ícono de Overol (HTML seguro: no lleva datos del usuario)."""
    return (
        f'<img class="{css}" src="{_data_uri(FAVICON)}" width="{size}" height="{size}" '
        'alt="" aria-hidden="true">'
    )


def logo_html(size="md"):
    """Logo completo, que ya trae el lema. size: "sm" (barra superior), "md" (menú lateral)
    o "lg" (pantalla de ingreso)."""
    return (
        f'<img class="brand-logo brand-{size}" src="{_data_uri(LOGO_WEB)}" '
        f'width="{LOGO_WIDTHS[size]}" alt="Overol, {TAGLINE.lower()}">'
    )
