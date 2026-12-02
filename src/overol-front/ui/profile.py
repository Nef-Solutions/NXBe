"""
Perfiles con estructura tipo LinkedIn.

  ┌───────────────────────────────────────────┐
  │  PORTADA                                  │
  │  (avatar)  Nombre                         │
  │            Titular · oficios              │
  │            ubicación · ★ valoración    │
  │  [insignias]                              │
  │  [ estadísticas ]                         │
  └───────────────────────────────────────────┘
  Acerca de · Experiencia · Especialidades · Certificaciones ·
  Disponibilidad · Cobertura y tarifa · Opiniones de clientes
"""

from html import escape

import streamlit as st

from core.constants import DIAS_SEMANA, FEE_NOTE, ROLES
from core import api_client, catalog_api, requests_api
from ui.components import _html, avatar_content, stars



# Lo que el visitante ve al registrarse (el backend no se lo entrega sin sesión)
LOCKED_ITEMS = (
    "Nombre y foto del profesional",
    "Presentación y fotos de trabajos realizados",
    "Certificaciones de sus oficios",
    "Tarifa de visita, horario y comunas que atiende",
    "Comentarios de otros clientes",
)



def _is_pdf(url):
    return (url or "").lower().split("?")[0].endswith(".pdf")


@st.dialog("Certificación", width="large")
def show_certification(cert):
    """Muestra la certificación (PDF o imagen) en una ventana sobre la página."""
    title = f'Certificación de {cert["trade"]}' if cert["trade"] else "Certificación general"
    st.markdown(f"**{title}**")
    if cert.get("verified"):
        st.caption("Revisada por Overol")
    url = cert["url"]
    if not _is_pdf(url):
        st.image(url, use_container_width=True)
        return
    try:
        st.pdf(url, height=640)  # visor de PDF (paquete streamlit-pdf)
    except Exception:
        # Sin streamlit-pdf: el visor del navegador dentro de un marco
        import streamlit.components.v1 as components

        components.iframe(url, height=640)

def _chips(items, css=""):
    return "".join(f'<span class="chip {css}">{escape(i)}</span>' for i in items)


def _split(text):
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def _section(title, icon, body_html):
    st.markdown(
        _html(
            f"""
            <div class="psection">
                <h3>{f'<span class="psection-icon">{icon}</span>' if icon else ''}{escape(title)}</h3>
                {body_html}
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------
# Cabecera del profesional
# ------------------------------------------------------------

def profile_header(professional, anonymous=False):
    stats = catalog_api.stats(professional)
    trades = catalog_api.trades(professional)
    coverage = _split(professional["coverage"])

    name = f'Profesional #{professional["id"]}' if anonymous else professional["name"]
    # HTML ya seguro: foto personal, iniciales escapadas o el ícono anónimo
    avatar = avatar_content(professional["name"], professional.get("profile_photo"), anonymous)

    headline = " · ".join(t["trade"] for t in trades[:3])
    if len(trades) > 3:
        headline += f" · +{len(trades) - 3}"

    if coverage:
        place = coverage[0] + (f" y {len(coverage) - 1} comunas más" if len(coverage) > 1 else "")
        location = f"{escape(place)}"
    else:
        location = "Cobertura por definir"

    if stats["reviews"]:
        rating = (
            f'<span class="stars">{stars(stats["average"])}</span> '
            f'<b>{stats["average"]}</b> '
            f'<span class="muted">· {stats["reviews"]} opiniones</span>'
        )
    else:
        rating = '<span class="muted">Aún sin opiniones</span>'

    badges = []
    if professional["verified"]:
        badges.append('<span class="pbadge pbadge-ok">✓ Identidad verificada</span>')
    else:
        badges.append('<span class="pbadge pbadge-warn">Verificación pendiente</span>')
    badges.append(
        '<span class="pbadge pbadge-ok">Disponible</span>'
        if professional["availability"]
        else '<span class="pbadge pbadge-bad">No disponible</span>'
    )
    if stats["member_since"]:
        badges.append(f'<span class="pbadge">Miembro desde {escape(stats["member_since"])}</span>')

    years = f'{stats["years"]}' if stats["years"] is not None else "—"

    st.markdown(
        _html(
            f"""
            <div class="profile-card">
                <div class="profile-cover"></div>
                <div class="profile-body">
                    <div class="profile-avatar">{avatar}</div>
                    <h1>{escape(name)}</h1>
                    <div class="profile-headline">{escape(headline) or "Profesional"}</div>
                    <div class="profile-meta">{location}</div>
                    <div class="profile-rating">{rating}</div>
                    <div class="profile-badges">{"".join(badges)}</div>
                    <div class="profile-stats">
                        <div class="pstat"><div class="pstat-n">{stats["finished"]}</div><div class="pstat-l">Servicios finalizados</div></div>
                        <div class="pstat"><div class="pstat-n">{stats["reviews"]}</div><div class="pstat-l">Opiniones</div></div>
                        <div class="pstat"><div class="pstat-n">{escape(years)}</div><div class="pstat-l">Años de experiencia</div></div>
                    </div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------
# Secciones del profesional
# ------------------------------------------------------------

def profile_sections(professional, owner=False):
    """Secciones del perfil. `owner=True` muestra textos guía en lo que aún está vacío.
    Para un visitante (professional["locked"]) solo se muestran experiencia y especialidades,
    más un aviso de lo que verá al registrarse."""
    trades = catalog_api.trades(professional)
    locked = bool(professional.get("locked"))

    # ---------- Acerca de ----------
    about = (professional["about"] or "").strip()
    if about:
        _section("Acerca de", "", f'<p class="pabout">{escape(about)}</p>')
    elif owner:
        _section(
            "Acerca de", "",
            '<p class="muted">Aún no escribes tu presentación. Cuéntales a los clientes '
            "quién eres y cómo trabajas.</p>",
        )

    # ---------- Experiencia (una entrada por oficio) ----------
    entries = ""
    for trade in trades:
        total, average = catalog_api.rating(professional, trade["trade"])
        years = (
            f'{trade["years_experience"]} años de experiencia'
            if trade["years_experience"] is not None
            else "Experiencia no informada"
        )
        if total is None:
            rating = ""  # el backend aún no valora por oficio
        elif total:
            rating = (
                f'<span class="stars">{stars(average)}</span> <b>{average}</b> '
                f'<span class="muted">· {total} evaluaciones</span>'
            )
        else:
            rating = '<span class="muted">Aún sin evaluaciones</span>'
        specs = _chips(_split(trade["specialties"]))
        entries += (
            '<div class="exp-item">'
            '<div class="exp-body">'
            f'<div class="exp-title">{escape(trade["trade"])}</div>'
            f'<div class="exp-sub">{escape(years)}</div>'
            f'<div class="exp-rating">{rating}</div>'
            f'<div class="chips">{specs}</div>'
            "</div></div>"
        )
    if entries:
        _section("Experiencia", "", entries)

    if locked:
        skills = []
        for trade in trades:
            skills += _split(trade["specialties"])
        if skills:
            _section("Especialidades", "", f'<div class="chips">{_chips(dict.fromkeys(skills))}</div>')
        items = "".join(
            f"<li>{escape(text)}</li>"
            for text in LOCKED_ITEMS
        )
        _section(
            "Regístrate para ver el perfil completo", "",
            '<p class="muted">Crea tu cuenta gratis o inicia sesión para ver:</p>'
            f'<ul class="locked-list">{items}</ul>',
        )
        return

    # ---------- Trabajos realizados (fotos del profesional, máximo 3) ----------
    photos = professional.get("work_photos") or []
    if photos:
        items = "".join(
            f'<a class="work-photo" href="{escape(p["url"], quote=True)}" target="_blank" rel="noopener" '
            f'title="Abrir la foto en una pestaña nueva">'
            f'<img src="{escape(p["url"], quote=True)}" alt="Trabajo realizado {n}" loading="lazy"></a>'
            for n, p in enumerate(photos, 1)
        )
        _section("Trabajos realizados", "", f'<div class="work-gallery">{items}</div>')
    elif owner:
        _section(
            "Trabajos realizados", "",
            '<p class="muted">Aún no subes fotos de tus trabajos. Agrégalas en «Mi perfil → Fotos de trabajos».</p>',
        )

    # ---------- Especialidades (aptitudes) ----------
    skills = []
    for trade in trades:
        skills += _split(trade["specialties"])
    if skills:
        _section("Especialidades", "", f'<div class="chips">{_chips(dict.fromkeys(skills))}</div>')
    elif owner:
        _section(
            "Especialidades", "",
            '<p class="muted">Agrega tus especialidades en «Editar mi perfil → Oficios y experiencia».</p>',
        )

    # ---------- Certificaciones ----------
    # El backend entrega la lista completa en «certifications»; si viniera vacía (versión
    # anterior del backend) se usan las de cada oficio
    cert_list = professional.get("certifications") or [
        {"trade": t["trade"], "url": t.get("certification_url"), "verified": None}
        for t in trades if t.get("certification_url")
    ]
    certs = ""
    for cert in cert_list:
        url = cert["url"]
        kind = "PDF" if _is_pdf(url) else "Imagen"
        title = f'Certificación de {escape(cert["trade"])}' if cert["trade"] else "Certificación general"
        state = " · revisada por Overol" if cert.get("verified") else ""
        certs += (
            '<div class="cert-item">'
            f'<div><div class="exp-title">{title}</div>'
            f'<div class="exp-sub">{kind} adjunta por el profesional{state}</div></div>'
            "</div>"
        )
    if certs:
        _section("Certificaciones", "", certs)
        # Se abren en una ventana dentro de la misma página (no en una pestaña nueva)
        columns = st.columns(min(len(cert_list), 3))
        for n, cert in enumerate(cert_list):
            label = f'Ver {cert["trade"]}' if cert["trade"] else "Ver certificación"
            with columns[n % len(columns)]:
                if st.button(label, key=f'cert_view_{professional["id"]}_{n}', icon=":material/visibility:",
                             use_container_width=True):
                    show_certification(cert)
    elif owner:
        _section(
            "Certificaciones", "",
            '<p class="muted">Aún no registras certificaciones. Súbelas en «Mi perfil → Oficios».</p>',
        )

    # ---------- Disponibilidad ----------
    work_days = _split(professional["work_days"])
    day_pills = "".join(
        f'<span class="dpill {"dpill-on" if d in work_days else ""}">{d}</span>'
        for d in DIAS_SEMANA
    )
    hours = (
        f'{professional["work_start"]} a {professional["work_end"]}'
        if professional["work_start"]
        else "No informado"
    )
    state = "Disponible para recibir solicitudes" if professional["availability"] else "No disponible por ahora"
    _section(
        "Disponibilidad", "",
        f'<div class="plabel">Días disponibles</div><div class="dpills">{day_pills}</div>'
        f'<div class="plabel">Horario</div><div>{escape(hours)}</div>'
        f'<div class="plabel">Estado</div><div>{state}</div>',
    )

    # ---------- Cobertura y tarifa ----------
    coverage = _split(professional["coverage"])
    _section(
        "Cobertura y tarifa", "",
        '<div class="plabel">Zona de cobertura</div>'
        f'<div class="chips">{_chips(coverage, "chip-trade") if coverage else "<span class=muted>Sin cobertura definida</span>"}</div>'
        '<div class="plabel">Tarifa de visita</div>'
        f'<div><b>{escape(professional["visit_fee"] or "Por definir")}</b></div>'
        f'<div class="fee-note">{escape(FEE_NOTE)}</div>',
    )


# ------------------------------------------------------------
# Opiniones (estilo «recomendaciones»)
# ------------------------------------------------------------

def profile_reviews(professional):
    """Opiniones con comentario (el perfil del backend ya trae sus opiniones)."""
    if professional.get("locked"):
        total, average = catalog_api.rating(professional)
        summary = (
            f'<span class="stars">{stars(average)}</span> <b>{average}</b> '
            f'<span class="muted">· {total} evaluaciones</span>'
            if total else '<span class="muted">Aún sin evaluaciones</span>'
        )
        _section(
            "Opiniones de clientes", "",
            f"<div>{summary}</div>"
            '<p class="muted">Los comentarios de los clientes se ven al iniciar sesión.</p>',
        )
        return

    reviews = catalog_api.reviews(professional)

    if not reviews:
        _section(
            "Opiniones de clientes", "",
            '<p class="muted">Aún no hay opiniones con comentario.</p>',
        )
        return

    body = ""
    for review in reviews:
        average = round(
            (review["quality"] + review["punctuality"] + review["treatment"]) / 3, 1
        )
        body += (
            '<div class="reco">'
            '<div class="reco-avatar">C</div>'
            '<div class="reco-body">'
            f'<div><span class="stars">{stars(average)}</span> <b>{average}</b> '
            f'<span class="chip chip-trade">{escape(review["trade"] or "Servicio")}</span></div>'
            f'<div class="reco-text">“{escape(review["comment"])}”</div>'
            '<div class="who">Cliente de Overol</div>'
            "</div></div>"
        )
    _section("Opiniones de clientes", "", body)


# ------------------------------------------------------------
# Cabecera del perfil personal (cliente / profesional)
# ------------------------------------------------------------

def profile_user_header(user):
    """Cabecera del perfil personal con los datos de /auth/me/. Para el cliente, cifras
    de sus solicitudes (las evaluaciones hechas vuelven en la etapa D)."""
    role = ROLES.get(user["role"], user["role"])
    place = f"{escape(user['commune'])}" if user["commune"] else ""

    badges = f'<span class="pbadge">{role}</span>'
    stat_html = ""
    if user["role"] == "cliente":
        try:
            requests = requests_api.list_requests()
        except api_client.ApiError:
            requests = None
        if requests is not None:
            finished = sum(1 for r in requests if r["raw_status"] == "COMPLETED")
            stat_html = (
                '<div class="profile-stats">'
                f'<div class="pstat"><div class="pstat-n">{len(requests)}</div><div class="pstat-l">Solicitudes</div></div>'
                f'<div class="pstat"><div class="pstat-n">{finished}</div><div class="pstat-l">Servicios finalizados</div></div>'
                "</div>"
            )

    st.markdown(
        _html(
            f"""
            <div class="profile-card">
                <div class="profile-cover"></div>
                <div class="profile-body">
                    <div class="profile-avatar">{avatar_content(user["name"], user.get("profile_photo"))}</div>
                    <h1>{escape(user["name"])}</h1>
                    <div class="profile-headline">{role} en Overol</div>
                    <div class="profile-meta">{place}</div>
                    <div class="profile-badges">{badges}</div>
                    {stat_html}
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )
