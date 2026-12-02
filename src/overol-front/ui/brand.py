"""Marca de Overol: el ícono del overol y el logo completo (ícono + «OVEROL» + lema).

El ícono es un SVG dibujado a partir del logo oficial (overol azul marino con botones y
bolsillo naranjos). Se inserta como <img src="data:image/svg+xml;base64,..."> porque
st.markdown no deja pasar bien un <svg> en línea.
"""

import base64
from functools import lru_cache
from pathlib import Path

NAVY = "#0D1B33"
ORANGE = "#DD7A0D"
WHITE = "#FFFFFF"
TAGLINE = "Tu hogar en buenas manos"

# Ícono para la pestaña del navegador (st.set_page_config): recorte del logo oficial
FAVICON = Path(__file__).resolve().parent.parent / "assets" / "overol-icono.png"


def overall_svg(tile=True):
    """SVG del overol. `tile=True` lo dibuja sobre un cuadrado blanco redondeado (como en
    el logo oficial); `tile=False`, solo el overol, para fondos claros."""
    background = f'<rect width="100" height="100" rx="22" fill="{WHITE}"/>' if tile else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f"{background}"
        # Tirantes
        f'<rect x="32" y="13" width="8" height="26" rx="4" fill="{NAVY}"/>'
        f'<rect x="60" y="13" width="8" height="26" rx="4" fill="{NAVY}"/>'
        # Peto y piernas (separadas desde la mitad hacia abajo)
        f'<path d="M30 36 Q30 32 34 32 H66 Q70 32 70 36 V85 Q70 88 67 88 H55 Q53 88 53 85 V64 '
        f'H47 V85 Q47 88 45 88 H33 Q30 88 30 85 Z" fill="{NAVY}"/>'
        # Botones de los tirantes
        f'<circle cx="35.5" cy="35" r="3.4" fill="{ORANGE}"/>'
        f'<circle cx="64.5" cy="35" r="3.4" fill="{ORANGE}"/>'
        # Bolsillo: blanco con borde superior naranjo
        f'<rect x="39" y="45" width="22" height="13" rx="2.5" fill="{WHITE}"/>'
        f'<rect x="39" y="44.5" width="22" height="4.5" rx="2.2" fill="{ORANGE}"/>'
        "</svg>"
    )


@lru_cache(maxsize=4)
def overall_data_uri(tile=True):
    encoded = base64.b64encode(overall_svg(tile).encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def overall_img(size=28, tile=True, css="brand-icon"):
    """<img> del overol (HTML seguro: no lleva datos del usuario)."""
    return (
        f'<img class="{css}" src="{overall_data_uri(tile)}" width="{size}" height="{size}" '
        'alt="" aria-hidden="true">'
    )


def logo_html(variant="light", size="md", tagline=False):
    """Logo completo: ícono + «OVEROL» (+ barra naranja y lema).

    variant: "light" (fondo claro: texto marino) o "dark" (fondo oscuro: texto blanco).
    size: "sm" (barra superior), "md" (menú lateral) o "lg" (pantalla de ingreso).
    """
    icon_size = {"sm": 34, "md": 44, "lg": 72}[size]
    tag = (
        '<span class="brand-bar"></span>'
        f'<span class="brand-tagline">{TAGLINE}</span>'
        if tagline else ""
    )
    return (
        f'<span class="brand brand-{variant} brand-{size}" role="img" aria-label="Overol, {TAGLINE.lower()}">'
        f"{overall_img(icon_size, tile=True)}"
        f'<span class="brand-text"><span class="brand-name">OVEROL</span>{tag}</span>'
        "</span>"
    )
