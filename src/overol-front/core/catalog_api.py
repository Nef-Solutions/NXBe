"""
Catálogo y perfiles públicos (tarjetas, filtros, perfil y opiniones) desde /api/catalog/.

Traduce las respuestas del backend a la forma que usan las tarjetas y los perfiles
(ui/components.format_professional_card, ui/profile, views/shared).

Mientras el backend no los tenga (PEDIDO 5.3 a 5.5): no hay valoración por oficio,
ni oficio en cada opinión, ni cantidad de servicios finalizados.
"""

import re
import unicodedata
from urllib.parse import urlencode

import streamlit as st

from core import api_client
from core.oficios import oficio_visible
from core.constants import DIAS_COMPLETOS, PALABRAS_CLAVE_OFICIO

# «Lunes» → «Lun» (el backend guarda los días con nombre completo)
DIAS_CORTOS = {full.lower(): short for short, full in DIAS_COMPLETOS.items()}
MAX_PAGINAS = 10


@st.cache_data(ttl=30, show_spinner=False)
def _cached_get(path, viewer):
    """GET al catálogo guardado en caché 30 s. `viewer` separa la caché por quién mira: el
    backend entrega nombre, foto, cobertura y horario solo a clientes, administradores y al
    propio profesional, así que la respuesta de un usuario no puede servirse a otro."""
    return api_client.request("GET", path, auth=viewer != "public")


def _viewer():
    """«user:<id>» con sesión iniciada; «public» para un visitante."""
    user = st.session_state.get("me")
    if st.session_state.get("authenticated") and user and user.get("id"):
        return f"user:{user['id']}"
    return "public"


def _get(path):
    # Los errores no quedan en caché. Con sesión se envía el token (si no, el backend trata
    # al usuario como visitante y oculta nombre, cobertura y horario)
    viewer = _viewer()
    try:
        return _cached_get(path, viewer)
    except api_client.ApiError as error:
        if viewer == "public" or error.status != 401:
            raise
        return _cached_get(path, "public")  # sesión vencida: se muestra la vista pública


# ------------------------------------------------------------
# Traducción de la respuesta de la API
# ------------------------------------------------------------

def _fee(value):
    try:
        amount = int(float(value or 0))
    except (TypeError, ValueError):
        return ""
    return f"${amount:,}".replace(",", ".") if amount else ""


def _keywords_by_category():
    try:
        return {
            c["id"]: [k.strip() for k in (c.get("keywords") or "").split(",") if k.strip()]
            for c in _categories()
        }
    except api_client.ApiError:
        return {}


def from_api(data, anonymous=False):
    """Profesional de la API con las claves de la base local. `anonymous` quita el nombre."""
    days = [DIAS_CORTOS[str(d).strip().lower()] for d in data.get("work_days") or []
            if str(d).strip().lower() in DIAS_CORTOS]
    start = (data.get("work_start") or "")[:5]
    end = (data.get("work_end") or "")[:5]
    if anonymous:
        name = ""
    else:
        # El backend envía null en el nombre cuando quien mira no puede verlo
        name = (data.get("name") or " ".join(
            part for part in (data.get("first_name"), data.get("last_name")) if part
        )).strip() or f"Profesional #{data['id']}"

    keywords = _keywords_by_category()
    trades = [
        {
            "trade": t.get("category") or "",
            "trade_id": t.get("id"),
            "category_id": t.get("category_id"),
            # Palabras clave del oficio en el backend, para la búsqueda del front
            "keywords": keywords.get(t.get("category_id"), []),
            "specialties": ",".join(s.get("name", "") for s in t.get("specialties") or []),
            # Para solicitar una visita: especialidad opcional (si el oficio no tiene, va solo el oficio)
            "specialty_list": [{"id": s["id"], "name": s.get("name", "")} for s in t.get("specialties") or []],
            "years_experience": t.get("years_experience"),
            # URL completa del archivo de certificación del oficio (PDF o imagen), o ""
            "certification_url": api_client.media_url(t.get("certification")),
        }
        for t in data.get("trades") or []
        if oficio_visible(t.get("category"))  # los oficios retirados no se muestran
    ]

    opinions = data.get("opinions")
    if opinions is not None:
        opinions = [
            {
                "quality": o.get("quality") or 0,
                "punctuality": o.get("punctuality") or 0,
                "treatment": o.get("treatment") or 0,
                "comment": o.get("comment") or "",
                "trade": "",
            }
            for o in opinions
        ]

    return {
        "id": data["id"],
        "name": name,
        # True si todos sus oficios fueron retirados de la plataforma: no se muestra en el catálogo
        "only_retired_trades": bool(data.get("trades")) and not trades,
        "about": data.get("bio") or "",
        "coverage": ",".join(data.get("coverage") or []),
        "work_days": ",".join(days),
        "work_start": start,
        "work_end": end,
        "schedule": f"{', '.join(days)} · {start}–{end}" if days and start else ", ".join(days),
        "visit_fee": _fee(data.get("visit_fee")),
        # El catálogo del backend solo entrega profesionales aprobados
        "verified": 1,
        "availability": 1,
        "trades": trades,
        # Fotos de trabajos realizados (máximo 3), con URL completa
        "work_photos": [
            {"id": p.get("id"), "url": api_client.media_url(p.get("image"))}
            for p in data.get("work_photos") or []
            if p.get("image")
        ],
        # Foto personal (solo llega a clientes y administradores), URL completa o ""
        "profile_photo": api_client.media_url(data.get("profile_photo")),
        # Certificaciones subidas: la general del perfil y la de cada oficio activo
        "certifications": [
            {
                "trade": c.get("category") or "",
                "url": api_client.media_url(c.get("url")),
                "verified": c.get("verified"),
            }
            for c in data.get("certifications") or []
            if c.get("url") and (not c.get("category") or oficio_visible(c.get("category")))
        ],
        "rating_avg": round(float(data.get("rating_avg") or 0), 2),
        # Cantidad de evaluaciones (llega también a visitantes, aunque sin los comentarios)
        "rating_count": data.get("rating_count"),
        # Visitante: el backend no entrega presentación, tarifa, fotos, certificaciones ni comentarios
        "locked": bool(anonymous),
        # Atiende el apartado urgente (y no está suspendido por strikes)
        "accepts_urgent": bool(data.get("accepts_urgent")),
        "opinions": opinions,
    }


# ------------------------------------------------------------
# Datos que usan las tarjetas y los perfiles
# ------------------------------------------------------------

def trades(professional):
    return professional["trades"]


def rating(professional, trade=None):
    """(cantidad, promedio). La cantidad es None si no se conoce (el listado no la trae) y
    la valoración por oficio todavía no existe en el backend: devuelve (None, None)."""
    if trade:
        return None, None
    opinions = professional["opinions"]
    if opinions and not professional.get("locked"):
        return len(opinions), professional["rating_avg"]
    count = professional.get("rating_count")
    if count is None and opinions is not None:
        count = len(opinions)
    return count, professional["rating_avg"]


def stats(professional):
    years = [t["years_experience"] for t in professional["trades"] if t["years_experience"] is not None]
    total, average = rating(professional)
    return {
        "finished": "—",
        "reviews": total or 0,
        "average": average,
        "years": max(years) if years else None,
        "member_since": "",
    }


def reviews(professional, limit=5):
    """Opiniones con comentario, sin datos del cliente."""
    return [o for o in professional["opinions"] or [] if o["comment"]][:limit]


# ------------------------------------------------------------
# Filtros y búsqueda
# ------------------------------------------------------------

def _categories():
    """Oficios del catálogo sin los retirados de la plataforma (core.oficios.OFICIOS_EXCLUIDOS)."""
    data = _get("catalog/categories/") or []
    items = data.get("results", []) if isinstance(data, dict) else data
    return [c for c in items if oficio_visible(c.get("name"))]


def _specialties(category_id=None):
    query = f"?{urlencode({'category_id': category_id})}" if category_id else ""
    return _get(f"catalog/specialties/{query}") or []


def trade_options():
    return [c["name"] for c in _categories()]


def specialty_options(trade):
    category_id = _category_id(trade) if trade != "Todas" else None
    if trade != "Todas" and category_id is None:
        return []
    return list(dict.fromkeys(s["name"] for s in _specialties(category_id)))


def _category_id(trade):
    return next((c["id"] for c in _categories() if c["name"] == trade), None)


def _specialty_id(specialty, category_id=None):
    return next((s["id"] for s in _specialties(category_id) if s["name"] == specialty), None)


def list_professionals(trade="Todas", specialty="Todas", commune="Todas", anonymous=False, urgent=False):
    """
    Profesionales disponibles con esos filtros. El oficio, la especialidad y la comuna se
    piden al backend; la palabra clave se aplica después en el front (search_professionals),
    porque la del backend distingue tildes y busca por nombre.
    """
    params = {"page_size": 50}

    if trade != "Todas":
        params["category_id"] = _category_id(trade)
        if params["category_id"] is None:
            return []

    if specialty != "Todas":
        params["specialty_id"] = _specialty_id(specialty, params.get("category_id"))
        if params["specialty_id"] is None:
            return []

    if commune != "Todas":
        params["commune"] = commune

    if urgent:
        params["urgent"] = "true"

    found = {}
    for page in range(1, MAX_PAGINAS + 1):
        data = _get("catalog/professionals/?" + urlencode({**params, "page": page}))
        results = data.get("results", []) if isinstance(data, dict) else data or []
        for item in results:
            found.setdefault(item["id"], item)  # el backend puede repetir filas al filtrar
        if not isinstance(data, dict) or not data.get("next"):
            break

    professionals = [from_api(item, anonymous) for item in found.values()]
    return [p for p in professionals if not p["only_retired_trades"]]


def get_professional(professional_id, anonymous=False):
    """Perfil completo (con opiniones). None si no existe o no está aprobado."""
    try:
        data = _get(f"catalog/professionals/{int(professional_id)}/")
    except api_client.ApiError as error:
        if error.status == 404:
            return None
        raise
    professional = from_api(data, anonymous)
    # Solo ofrece oficios retirados de la plataforma: igual que si no estuviera en el catálogo
    return None if professional["only_retired_trades"] else professional


# ------------------------------------------------------------
# Búsqueda por palabra clave (Historia 4.16), sobre los resultados del backend
# ------------------------------------------------------------

def normalize_text(text):
    """Minúsculas y sin tildes (la ñ pasa a n), para comparar lo que escribe una persona."""
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


# Palabras que no aportan a la búsqueda: «fuga de agua» busca «fuga» y «agua»
_STOPWORDS = {
    "a", "al", "con", "de", "del", "el", "en", "la", "las", "los", "me", "mi",
    "mis", "o", "para", "por", "que", "se", "un", "una", "y",
}


def search_professionals(professionals, text, include_name=True):
    """
    Filtra por palabra clave, sin distinguir mayúsculas ni tildes. Busca en el nombre (solo si
    include_name), oficios activos, especialidades, presentación y palabras clave de cada oficio
    (las del backend más PALABRAS_CLAVE_OFICIO). Con varias palabras deben coincidir TODAS.
    Nunca busca en datos de contacto ni personales (correo, teléfono, dirección, RUT).
    """
    words = [w for w in re.findall(r"\w+", normalize_text(text)) if w not in _STOPWORDS]

    if not words:
        return professionals

    result = []

    for row in professionals:
        parts = [row["about"]]
        parts += [t["trade"] for t in row["trades"]]
        parts += [t["specialties"] for t in row["trades"]]
        if include_name:
            parts.append(row["name"])

        keywords = [
            normalize_text(k)
            for t in row["trades"]
            for k in PALABRAS_CLAVE_OFICIO.get(t["trade"], []) + list(t.get("keywords", []))
        ]
        haystack = normalize_text(" ".join(p or "" for p in parts)) + " " + " ".join(keywords)

        # Una palabra coincide si aparece en el texto del profesional, o si contiene una
        # palabra clave de sus oficios («cañerías» contiene «caneria»).
        if all(
            w in haystack or any(len(k) >= 4 and k in w for k in keywords)
            for w in words
        ):
            result.append(row)

    return result
