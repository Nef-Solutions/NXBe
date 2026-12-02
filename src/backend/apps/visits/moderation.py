"""Ayuda para moderar comentarios de calificaciones.

Marca los comentarios que conviene revisar: los reportados, los que ponen nota baja en «trato»
y los que contienen palabras ofensivas o amenazas. Es solo una alerta para el administrador:
nada se oculta ni se sanciona solo; la decisión la toma una persona.
"""

import re
import unicodedata

from django.db.models import Q

# Términos sin tildes y en minúscula. Se comparan contra el comentario normalizado.
OFFENSIVE_TERMS = (
    'weon', 'weona', 'huevon', 'aweonao', 'ahueonao', 'conchetumare', 'conchesumadre', 'ctm', 'csm',
    'culiao', 'culiado', 'maricon', 'maraco', 'mierda', 'puta', 'puto', 'hijo de puta',
    'idiota', 'estupido', 'estupida', 'imbecil', 'tarado', 'tarada', 'pelotudo', 'inutil',
    'ladron', 'ladrona', 'estafador', 'estafadora', 'sinverguenza', 'rata', 'basura', 'asqueroso',
    'asquerosa', 'cerdo', 'cerda', 'mugriento', 'flaite', 'te voy a matar', 'te voy a pegar',
    'amenaz', 'te voy a denunciar', 'insult', 'grit', 'agresiv', 'prepotente', 'acoso', 'acosador',
)

# Formas con tilde para poder filtrar en la base de datos (que guarda el texto original).
_DB_VARIANTS = {
    'estupido': ('estúpido',), 'estupida': ('estúpida',), 'imbecil': ('imbécil',), 'inutil': ('inútil',),
    'ladron': ('ladrón',), 'sinverguenza': ('sinvergüenza',), 'maricon': ('maricón',), 'huevon': ('huevón',),
    'weon': ('weón',), 'agresiv': ('agresiv',), 'amenaz': ('amenaz',),
}

LOW_TREATMENT = 2  # nota de trato que se considera señal de mal trato (1 o 2 de 5)


def _normalize(text):
    text = unicodedata.normalize('NFKD', (text or '').casefold())
    return ''.join(char for char in text if not unicodedata.combining(char))


def flagged_terms(comment):
    """Términos ofensivos que aparecen en el comentario (como palabra o inicio de palabra)."""
    normalized = _normalize(comment)
    return [term for term in OFFENSIVE_TERMS if re.search(rf'\b{re.escape(term)}', normalized)]


def offensive_q():
    """Filtro aproximado para la base de datos (contiene alguno de los términos)."""
    query = Q()
    for term in OFFENSIVE_TERMS:
        query |= Q(comment__icontains=term)
        for variant in _DB_VARIANTS.get(term, ()):
            query |= Q(comment__icontains=variant)
    return query


def needs_review_q():
    """Reportados, con nota baja de trato o con palabras ofensivas."""
    return Q(is_reported=True) | Q(treatment__lte=LOW_TREATMENT) | offensive_q()
