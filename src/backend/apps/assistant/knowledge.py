"""Personalidad de Overil y respuestas sobre cómo funciona la página.

Overil es el asistente de Overol: cercano, con humor de taller y directo al grano. Las
preguntas sobre la página (suscripción, urgencias, cómo solicitar, tarifas, verificación,
calificaciones, reclamos, cuenta...) se responden aquí con textos fijos, revisados por el
equipo: no pasan por Gemini, así que no gastan cupo diario, no tienen costo y no pueden
inventar reglas que la página no tiene. Gemini se usa solo para elegir el oficio cuando la
persona describe un problema del hogar (services.answer_message).

Las respuestas no usan emojis (línea de diseño de la interfaz) y van en Markdown.
"""

import random
import re

from .policy import HOW_TO_RESPONSE, normalize_text

# Palabras que indican un problema concreto del hogar: si aparecen, el mensaje se clasifica
# con Gemini aunque también mencione algo de la página («necesito un gasfíter urgente»).
HOME_PROBLEM_TERMS = (
    'filtracion', 'humedad', 'fuga', 'gotera', 'gotea', 'goteo', 'bano', 'ducha', 'grifo',
    'banera', 'caneria', 'desague', 'wc', 'inodoro', 'lavaplatos', 'lavamanos', 'lavatorio',
    'llave de paso', 'calefont', 'caldera', 'agua caliente', 'enchufe', 'interruptor',
    'tablero electrico', 'cableado', 'cortocircuito', 'cerradura', 'puerta', 'ventana',
    'mueble', 'techo', 'canaleta', 'grieta', 'pared', 'se rompio', 'no funciona', 'no prende',
    'no enciende', 'arreglar', 'reparar', 'instalar', 'pintar', 'olor a gas', 'chispa',
)


def _has_home_problem(normalized):
    return any(term in normalized for term in HOME_PROBLEM_TERMS)


def _pick(options):
    return random.choice(options)


# ---------------------------------------------------------------------------
# Respuestas por tema. Cada una recibe el rol («CLIENT», «PROFESSIONAL», ...) y devuelve texto.
# ---------------------------------------------------------------------------

def _greeting(role):
    if role == 'PROFESSIONAL':
        return _pick((
            '¡Hola! Soy **Overil**, el ayudante de Overol. Pregúntame cómo '
            'funcionan las **urgencias**, los **strikes**, tu **perfil** o la **verificación**, '
            'y te explico en corto.',
            '¡Buenas! Aquí **Overil**, listo con la caja de herramientas. ¿Dudas con tus '
            'solicitudes, urgencias o perfil? Dispara nomás.',
        ))
    return _pick((
        '¡Hola! Soy **Overil**, el ayudante de Overol. Cuéntame qué se echó a perder en tu casa '
        'y te digo qué oficio buscar, o pregúntame cómo funciona la página: **suscripción**, '
        '**solicitudes**, **urgencias**, **tarifas**...',
        '¡Buenas! Aquí **Overil**, con el overol puesto y las ganas de ayudar. ¿Qué necesitas '
        'arreglar? También te puedo explicar cómo solicitar una visita o cómo funciona la suscripción.',
    ))


def _thanks(role):
    return _pick((
        '¡De nada! Para eso estoy. Si se suelta otra tuerca, aquí ando.',
        '¡Un gusto ayudarte! Cualquier otra duda, me avisas.',
        '¡Cuando quieras! Overil siempre de turno.',
    ))


def _who(role):
    return (
        'Soy **Overil**, el asistente de Overol. Hago dos cosas:\n\n'
        '1. Si me cuentas qué falla en tu hogar, te digo **qué oficio** buscar en el catálogo.\n'
        '2. Te explico **cómo funciona la página**: suscripción, solicitudes, urgencias, '
        'tarifas, verificación, calificaciones y tu cuenta.\n\n'
        'No hago diagnósticos ni doy instrucciones de reparación: eso se lo dejo a los '
        'profesionales, que para eso están verificados.'
    )


def _what_is_overol(role):
    return (
        '**Overol** conecta a personas que necesitan arreglar algo en su casa con '
        '**profesionales de oficios verificados**: gasfíteres, electricistas, carpinteros, '
        'pintores y muchos más.\n\n'
        '- Comparas perfiles, experiencia, certificaciones y opiniones reales.\n'
        '- Solicitas una visita y coordinas directo con quien hará el trabajo.\n'
        '- La tarifa se paga **directo al profesional**: Overol no cobra comisión.\n\n'
        'Nuestro lema lo dice todo: *tu hogar en buenas manos*.'
    )


def _subscription(role):
    if role == 'PROFESSIONAL':
        return (
            'Buenas noticias: los profesionales **no pagan suscripción**. Basta con estar '
            '**verificado** y **disponible** para aparecer en el catálogo.\n\n'
            'La suscripción mensual la paga el cliente ($5.000) para poder enviar solicitudes.'
        )
    return (
        'La suscripción cuesta **$5.000 al mes** y se paga con **Webpay**.\n\n'
        '- **Sin suscripción** puedes buscar profesionales y ver sus perfiles.\n'
        '- **Con suscripción** puedes **enviar solicitudes**, normales y urgentes.\n'
        '- La renovación es manual: no hay cobros automáticos. Si renuevas antes de que venza, '
        'el mes nuevo se suma al que te queda.\n\n'
        'La contratas en **«Suscripción»**, en el menú o en «Mi cuenta».'
    )


def _how_to_request(role):
    if role == 'PROFESSIONAL':
        return (
            'Las solicitudes te llegan a la sección **«Solicitudes»**, con un aviso en '
            '«Notificaciones». Tienes **72 horas** para aceptar o rechazar una solicitud normal '
            '(y **3 horas** si es urgente). Cuando aceptas, el cliente ve tus datos de contacto '
            'y tú los suyos.'
        )
    return (
        'Pedir una visita es así de simple:\n\n'
        '1. Entra a **«Buscar profesionales»** y filtra por oficio, especialidad o comuna.\n'
        '2. Abre un perfil con **«Ver perfil y solicitar visita»**.\n'
        '3. Elige el oficio, la comuna, una fecha y un horario dentro de su horario de atención, '
        'y **describe el trabajo**.\n'
        '4. Envía la solicitud. El profesional tiene **72 horas** para aceptarla.\n\n'
        'Sus datos de contacto se habilitan cuando acepta. Necesitas la **suscripción mensual** '
        'vigente para enviar solicitudes.'
    )


def _urgent(role):
    if role == 'PROFESSIONAL':
        return (
            'El apartado **urgente** es opcional y lo activas en tu sección **«Urgencias»**.\n\n'
            '- Una solicitud urgente tiene **3 horas** para ser aceptada.\n'
            '- Si vence sin que la aceptes, recibes **1 strike**. Rechazarla **no** da strike.\n'
            '- Con **3 strikes** vigentes se suspende tu servicio urgente por **1 mes**.\n'
            '- Puedes **apelar** cada strike desde «Urgencias»; lo revisa el equipo de soporte.'
        )
    return (
        'Para algo que no puede esperar está el modo **urgente**:\n\n'
        '1. En «Buscar profesionales» activa el filtro **«Urgente»**: verás solo a quienes '
        'atienden urgencias.\n'
        '2. En su perfil, activa **«Solicitud urgente»**. No eliges fecha ni hora: es para hoy.\n'
        '3. El profesional tiene **3 horas** para aceptarla. Si no responde, la solicitud vence '
        'y puedes buscar a otra persona.\n\n'
        'Y ojo: ante **olor a gas, chispas o humo**, primero aléjate y llama a emergencias.'
    )


def _strikes(role):
    return (
        'Los **strikes** son para el apartado urgente:\n\n'
        '- Si un profesional deja vencer una solicitud urgente (3 horas) sin aceptarla, '
        'recibe **1 strike**. Rechazarla no da strike.\n'
        '- Con **3 strikes** vigentes, su servicio urgente queda suspendido **1 mes**.\n'
        '- Cada strike se puede **apelar** una vez desde «Urgencias», y el equipo lo revisa.'
    )


def _prices(role):
    return (
        'Cada profesional define su **tarifa de visita**, y la ves en su perfil al iniciar '
        'sesión. El precio del trabajo lo coordinan directamente entre ustedes.\n\n'
        'La tarifa se paga **directo al profesional**: Overol **no cobra comisión** por los '
        'trabajos. Lo único que se paga en la página es la suscripción del cliente ($5.000 al mes).'
    )


def _verification(role):
    if role == 'PROFESSIONAL':
        return (
            'Para aparecer en el catálogo tu cuenta debe estar **verificada**: el equipo revisa '
            'tu identidad con las fotos de tu carnet. Mientras tanto, tu perfil dice «pendiente '
            'de verificación».\n\n'
            'Además puedes subir una **certificación** por oficio (PDF o imagen). Cuando el '
            'equipo la revisa, aparece como «Revisada por Overol» en tu perfil.'
        )
    return (
        'Todos los profesionales del catálogo están **verificados**: el equipo de Overol '
        'revisa su identidad antes de que aparezcan.\n\n'
        'Muchos además suben **certificaciones** de sus oficios; las ves en su perfil, y las '
        'que el equipo revisó dicen «Revisada por Overol».'
    )


def _ratings(role):
    return (
        'Cuando el trabajo termina, el profesional lo marca como finalizado y el cliente lo '
        'confirma. Después **ambos se califican**: calidad, puntualidad y trato, de 1 a 5, '
        'con un **comentario obligatorio**.\n\n'
        'Solo opinan los clientes que contrataron a través de Overol, así que las opiniones son reales.'
    )


def _claims(role):
    return (
        'Si algo salió mal con un servicio, puedes dejar un **reclamo** en **«Mis reclamos»** '
        '(lo hace el cliente del servicio).\n\n'
        'Para cualquier otra consulta está la sección **«Soporte»** del menú: abres un ticket, el '
        'equipo te responde ahí mismo y te llega una notificación. Si el problema es con una '
        'solicitud, ábrelo desde esa solicitud para que vean el detalle.'
    )


def _missing_trade(role):
    return (
        'Si el oficio que buscas no está en el catálogo, pídenos que lo agreguemos: entra a '
        '**«Soporte»**, elige el tipo **«Agregar un oficio»** y cuéntanos cuál falta. El equipo '
        'lo revisa y te responde por ahí.'
    )


def _cancel(role):
    return (
        'Una solicitud **pendiente** se puede cancelar:\n\n'
        '- **Cliente:** desde «Mis solicitudes», manteniendo presionado el botón de cancelar.\n'
        '- **Profesional:** desde «Solicitudes», indicando el motivo.'
    )


def _become_professional(role):
    return (
        '¡Qué bueno que quieras sumarte al equipo de los que sí saben arreglar cosas! Para ofrecer tus servicios:\n\n'
        '1. En la portada, entra a **«¿Eres profesional? Ofrecer mis servicios»** y crea tu cuenta '
        'como **profesional**.\n'
        '2. Sube las fotos de tu **carnet**, elige tus **oficios** y las **comunas** donde trabajas.\n'
        '3. Configura tu **horario** y tu **tarifa de visita**.\n'
        '4. Espera la **verificación** del equipo y listo: apareces en el catálogo.\n\n'
        'Los profesionales no pagan suscripción.'
    )


def _coverage(role):
    return (
        'Overol funciona en las **52 comunas de la Región Metropolitana**. Cada profesional '
        'elige en qué comunas trabaja, y en «Buscar profesionales» puedes filtrar por '
        '**zona de cobertura**.'
    )


def _account(role):
    return (
        'Todo lo de tu cuenta está en **«Mi perfil»** y **«Mi cuenta»**:\n\n'
        '- Cambiar tu **foto**, teléfono, comuna o dirección.\n'
        '- **Cambiar la contraseña** desde «Mi cuenta».\n'
        '- La dirección de tu cuenta es la que se usa en tus solicitudes de visita.'
    )


def _privacy(role):
    return (
        'Tus datos se cuidan:\n\n'
        '- El RUT, el domicilio y los documentos de verificación **nunca** se muestran a otros usuarios.\n'
        '- Los datos de contacto se comparten **solo** cuando el profesional acepta una solicitud.\n'
        '- A mí no me escribas datos personales: tus mensajes se procesan con un servicio de '
        'Google para elegir el oficio.'
    )


def _search(role):
    return (
        'En **«Buscar profesionales»** puedes escribir lo que necesitas (por ejemplo «fuga», '
        '«enchufe» o el nombre de alguien) y los resultados se actualizan **mientras escribes**. '
        'También filtras por **oficio**, **especialidad**, **comuna** y el modo **urgente**, '
        'y ordenas por mejor evaluados.'
    )


# (patrones sobre el texto normalizado, respuesta). El orden importa: gana el primero.
TOPICS = (
    ((r'\bstrikes?\b', r'\bsuspension\b', r'\bsuspendid', r'\bapelar\b', r'\bapelacion'), _strikes),
    ((r'\burgencias?\b', r'\burgentes?\b'), _urgent),
    ((r'\bsuscri', r'\bsubscri', r'\bmembresia\b', r'\bmensualidad\b', r'\bwebpay\b', r'\bplan\b'), _subscription),
    ((r'\bcancel', r'\banular\b'), _cancel),
    ((r'\b(?:soy|ser|como|quiero)\b.{0,25}\bprofesional\b', r'\bofrecer\b.{0,20}\bservicios\b',
      r'\btrabajar (?:con|en) (?:ustedes|overol)\b', r'\bregistrarme como\b'), _become_professional),
    ((r'\bverifica', r'\bcertifica', r'\bconfiable', r'\bes seguro\b', r'\bseguro que\b'), _verification),
    ((r'\b(?:solicit|pedir|pido|agendar|agendo|contratar|contrato)\w*\b',), _how_to_request),
    ((r'\b(?:cuanto cuesta|precio|precios|cobran|cobra|comision|tarifa|tarifas|pagar|pago|cobro)\b',), _prices),
    ((r'\bcalifica', r'\bvalora', r'\bopinion', r'\bresena', r'\bestrellas\b', r'\bevaluar\b'), _ratings),
    ((r'\bfalta (?:un |el |mi )?oficio', r'\bno (?:esta|encuentro|aparece|hay) (?:el |mi |un |ese )?oficio',
      r'\bagregar (?:un |mi |el )?oficio', r'\bnuevo oficio\b'), _missing_trade),
    ((r'\breclam', r'\bsoporte\b', r'\bqueja', r'\btickets?\b'), _claims),
    ((r'\bcomunas?\b', r'\bcobertura\b', r'\bregion metropolitana\b', r'\bzona\b'), _coverage),
    ((r'\bcontrasena\b', r'\bclave\b', r'\bmi cuenta\b', r'\bmi perfil\b', r'\bfoto de perfil\b',
      r'\bcambiar (?:mi )?(?:correo|telefono|direccion)\b'), _account),
    ((r'\bprivacidad\b', r'\bmis datos\b', r'\bdatos personales\b'), _privacy),
    ((r'\bbuscar\b', r'\bbusqueda\b', r'\bbuscador\b', r'\bfiltr'), _search),
    ((r'\bque es overol\b', r'\bque hace overol\b', r'\bcomo funciona (?:la pagina|overol|esto)\b',
      r'\bde que se trata\b'), _what_is_overol),
    ((r'\bquien eres\b', r'\bque eres\b', r'\bque haces\b', r'\bque puedes hacer\b', r'\bcomo te llamas\b',
      r'\bayuda\b'), _who),
)

# «¿Cómo abro / uso / prendo...?»: piden instrucciones, no un profesional. Si además cuentan
# una falla («cómo abro la puerta si se trabó»), sí se clasifica el oficio.
HOW_TO = re.compile(
    r'^(?:y )?como (?:se |puedo |hago para |le hago para )?'
    r'(?:abr|us|prend|encend|apag|program|configur|limpi|ajust|cierr|manej|regul|desconect|conect)\w*\b'
)
FAILURE_TERMS = (
    'no funciona', 'no prende', 'no enciende', 'no cierra', 'no abre', 'se rompio', 'roto', 'rota',
    'atasc', 'trab', 'falla', 'fuga', 'gotea', 'se quemo', 'chispa', 'olor a gas', 'malo', 'mala',
)

GREETING = re.compile(r'^(?:hola+|holi|buenas?|buen(?:os)? (?:dias|tardes|noches)|hey|wena+s?|alo)\b')
THANKS = re.compile(r'\b(?:gracias|grax|te pasaste|buena onda|genial|perfecto|excelente)\b')


def answer_about_page(message, role):
    """Respuesta fija si el mensaje es un saludo, un agradecimiento o una pregunta sobre la
    página. Devuelve None si hay que clasificar el problema con Gemini."""
    normalized = normalize_text(message).strip(' ¡!¿?.,')
    words = normalized.split()
    home_problem = _has_home_problem(normalized)

    if not home_problem:
        for patterns, answer in TOPICS:
            if any(re.search(pattern, normalized) for pattern in patterns):
                return answer(role)

    if HOW_TO.search(normalized) and not any(term in normalized for term in FAILURE_TERMS):
        return HOW_TO_RESPONSE

    if len(words) <= 6 and not home_problem:
        if THANKS.search(normalized):
            return _thanks(role)
        if GREETING.search(normalized):
            return _greeting(role)
    return None


# ---------------------------------------------------------------------------
# Frases con personalidad para lo que responde el clasificador
# ---------------------------------------------------------------------------

def trade_recommendation(trade_name):
    opening = _pick((
        '¡Eso tiene solución!',
        '¡Manos a la obra!',
        'Tranquilidad, que para eso estamos.',
        '¡Ya sé a quién llamar!',
    ))
    return (
        f'{opening} El oficio del catálogo que puede ayudarte es **{trade_name}**.\n\n'
        f'Búscalo en **«Buscar profesionales»** con el filtro **Oficio: {trade_name}** y revisa '
        'perfiles, opiniones y certificaciones. Si es algo que no puede esperar, activa el '
        'filtro **«Urgente»**.'
    )
