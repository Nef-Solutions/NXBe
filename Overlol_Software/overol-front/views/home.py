"""Portada de Overol: propuesta de valor con buscador, cifras, confianza, cómo funciona, oficios,
profesionales destacados y llamada a la acción final."""

from html import escape

import streamlit as st

from core import api_client, catalog_api
from ui.components import _html, format_professional_card, hero, metric_card, section
from views.shared import (
    category_buttons,
    close_professional,
    go_login_button,
    open_professional,
)

PASOS = [
    ("1", "Cuenta qué necesitas", "Elige un oficio o escribe el problema con tus palabras."),
    ("2", "Compara perfiles", "Revisa experiencia, especialidades, cobertura y opiniones reales."),
    ("3", "Solicita una visita", "Elige día y horario dentro de la disponibilidad del profesional."),
    ("4", "Coordina y evalúa", "Si acepta, ves su contacto. Al terminar, cuentas cómo te fue."),
]

CONFIANZA = [
    ("Profesionales verificados", "Revisamos la identidad de cada profesional antes de que aparezca en el catálogo."),
    ("Valoraciones reales", "Solo opinan los clientes que contrataron el servicio a través de Overol."),
    ("Contacto directo", "Coordinas día, precio y detalles directamente con el profesional."),
    ("Sin comisión por trabajo", "La tarifa se paga directo al profesional; Overol no cobra comisión."),
]


def _open_from_home(nav_key, prev_key, target, professional_id):
    # Callback: cambia de sección y abre el perfil sin que el menú lo descarte.
    st.session_state[nav_key] = target
    st.session_state[prev_key] = target
    open_professional(professional_id)


def _hero_search(nav_key, prev_key, target):
    # Callback del buscador de la portada: abre el catálogo con esa palabra clave.
    st.session_state[nav_key] = target
    st.session_state[prev_key] = target
    st.session_state["search_text"] = (st.session_state.get("hero_search_text") or "").strip()
    st.session_state["search_trade"] = "Todas"
    close_professional()


def _go_section(nav_key, prev_key, target):
    st.session_state[nav_key] = target
    st.session_state[prev_key] = target
    close_professional()


def _offer_services():
    # «Ofrecer mis servicios»: la pantalla de ingreso tiene la pestaña «Crear cuenta»
    st.session_state["show_login"] = True


def _hero_actions(anonymous, nav_key, prev_key, search_target):
    """Tarjeta bajo el bloque principal: buscador y acción secundaria."""
    with st.container(key="hero_actions"):
        with st.form("hero_search_form", clear_on_submit=False, border=False):
            c1, c2 = st.columns([4, 1.4], vertical_alignment="bottom")
            with c1:
                st.text_input(
                    "¿Qué necesitas arreglar?",
                    placeholder="Ej.: fuga en el baño, enchufe que no funciona, pintar una pieza",
                    key="hero_search_text",
                )
            with c2:
                st.form_submit_button(
                    "Buscar profesionales",
                    type="primary",
                    use_container_width=True,
                    icon=":material/search:",
                    on_click=_hero_search,
                    args=(nav_key, prev_key, search_target),
                )
        if anonymous:
            st.button(
                "¿Eres profesional? Ofrecer mis servicios",
                key="hero_offer",
                type="tertiary",
                icon=":material/handyman:",
                on_click=_offer_services,
            )
        else:
            st.button(
                "Ver mis solicitudes",
                key="hero_my_requests",
                type="tertiary",
                icon=":material/assignment:",
                on_click=_go_section,
                args=(nav_key, prev_key, "Mis solicitudes"),
            )


def _trust_strip():
    items = "".join(
        f'<div class="trust-item"><div class="trust-mark"></div><div>'
        f'<div class="trust-title">{escape(title)}</div><div class="trust-text">{escape(text)}</div></div></div>'
        for title, text in CONFIANZA
    )
    st.markdown(_html(f'<div class="trust-strip">{items}</div>'), unsafe_allow_html=True)


def _steps():
    items = "".join(
        f'<div class="step-card"><div class="step-number">{n}</div>'
        f'<h3>{escape(title)}</h3><div class="muted">{escape(text)}</div></div>'
        for n, title, text in PASOS
    )
    st.markdown(_html(f'<div class="steps">{items}</div>'), unsafe_allow_html=True)


def home_page(role, nav_key, prev_key, search_target, show_hero=True):
    """`role` es None para visitantes."""
    anonymous = role is None

    try:
        professionals = catalog_api.list_professionals(anonymous=anonymous)
    except api_client.ApiError:
        professionals = []  # sin backend, la portada se muestra sin cifras ni destacados

    # ---------------- Bloque principal ----------------
    if show_hero:
        hero(
            "Profesionales verificados para tu hogar,",
            "Gasfíteres, electricistas, carpinteros, pintores y más oficios. Compara perfiles, "
            "solicita una visita y coordina directo con quien hará el trabajo.",
            eyebrow="Marketplace de oficios para el hogar",
            highlight="sin intermediarios",
        )
        _hero_actions(anonymous, nav_key, prev_key, search_target)

    # ---------------- Cifras reales (del catálogo del backend) ----------------
    # «Opiniones de clientes» vuelve cuando el backend entregue la cantidad (PEDIDO 5.3)
    if professionals:
        trades = {t["trade"] for p in professionals for t in catalog_api.trades(p)}
        communes = {c for p in professionals for c in p["coverage"].split(",") if c}
        cols = st.columns(3)
        for col, (icon, label, value) in zip(
            cols,
            [
                ("", "Profesionales verificados", len(professionals)),
                ("", "Oficios con profesionales", len(trades)),
                ("", "Comunas con cobertura", len(communes)),
            ],
        ):
            with col:
                metric_card(value, label, icon)

    # ---------------- Confianza ----------------
    _trust_strip()

    # ---------------- Cómo funciona ----------------
    section("Cómo funciona")
    _steps()

    # ---------------- Oficios ----------------
    section("¿Qué necesitas arreglar?")
    st.caption("Elige un oficio para ver a los profesionales disponibles.")
    category_buttons(nav_key, search_target)

    # ---------------- Destacados ----------------
    featured = sorted(professionals, key=lambda p: catalog_api.rating(p)[1], reverse=True)[:3]

    if featured:
        section("Profesionales destacados")

        with st.container(key=f"pro_grid_home_{nav_key}"):
            cols = st.columns(3)
        for col, professional in zip(cols, featured):
            with col:
                format_professional_card(professional, anonymous=anonymous)
                st.button(
                    "Ver perfil",
                    key=f"home_feat_{nav_key}_{professional['id']}",
                    use_container_width=True,
                    on_click=_open_from_home,
                    args=(nav_key, prev_key, search_target, professional["id"]),
                )

    # ---------------- Llamada a la acción final ----------------
    if anonymous:
        with st.container(key="home_cta"):
            st.markdown(
                _html(
                    """
                    <div class="cta-band-text">
                        <div class="eyebrow">Empieza hoy</div>
                        <h2>¿Listo para solicitar una visita?</h2>
                        <p>Crea tu cuenta gratis para contactar profesionales y hacer seguimiento de tus servicios.</p>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
            go_login_button("go_login_home", "Crear mi cuenta gratis")
