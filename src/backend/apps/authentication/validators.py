import re
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


MAX_PUBLIC_UPLOAD_SIZE = 5 * 1024 * 1024
MAX_PUBLIC_IMAGE_PIXELS = 25_000_000


def uploaded_file_error(upload, allowed_extensions, max_size=MAX_PUBLIC_UPLOAD_SIZE):
    extension = upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
    expected_format = allowed_extensions.get(extension)
    if expected_format is None:
        return 'Formato no permitido. Usa PDF, JPG o PNG.'
    if upload.size == 0:
        return 'El archivo no puede estar vacío.'
    if upload.size > max_size:
        return 'El archivo no puede superar 5 MB.'

    try:
        upload.seek(0)
        if expected_format == 'PDF':
            header = upload.read(1024)
            upload.seek(max(0, upload.size - 2048))
            trailer = upload.read()
            if b'%PDF-' not in header or b'%%EOF' not in trailer:
                return 'El archivo no es un PDF válido.'
            return None

        with Image.open(upload) as image:
            image_format = image.format
            width, height = image.size
            if width * height > MAX_PUBLIC_IMAGE_PIXELS:
                return 'La imagen supera la resolución permitida.'
            image.verify()
        if image_format != expected_format:
            return 'El formato del contenido no coincide con la extensión del archivo.'
        return None
    except (
        OSError,
        UnidentifiedImageError,
        ValueError,
        Image.DecompressionBombError,
    ):
        return 'El archivo debe ser un PDF, JPG o PNG válido.'
    finally:
        upload.seek(0)

def validate_rut_chileno(rut: str) -> str:
    """
    Valida y formatea un RUT chileno usando algoritmo Módulo 11.
    Acepta formatos como: '12.345.678-5', '12345678-k', '123456785'.
    Retorna el RUT limpio en formato canónico: XXXXXXXX-X (con K mayúscula).
    """
    if not rut:
        raise ValidationError("El RUT no puede estar vacío.")

    # 1. Limpieza de caracteres de formato
    rut_limpio = rut.replace(".", "").replace("-", "").strip().upper()

    if len(rut_limpio) < 8 or len(rut_limpio) > 9:
        raise ValidationError("El largo del RUT no es válido.")

    cuerpo = rut_limpio[:-1]
    dv = rut_limpio[-1]

    if not cuerpo.isdigit():
        raise ValidationError("El cuerpo del RUT debe contener únicamente dígitos numéricos.")
    if set(cuerpo) == {'0'}:
        raise ValidationError("El cuerpo del RUT no puede estar compuesto solo por ceros.")

    # 2. Algoritmo Módulo 11
    suma = 0
    multiplicador = 2
    for c in reversed(cuerpo):
        suma += int(c) * multiplicador
        multiplicador = 2 if multiplicador == 7 else multiplicador + 1

    resto = suma % 11
    esperado = 11 - resto
    dv_calculado = 'K' if esperado == 10 else '0' if esperado == 11 else str(esperado)

    if dv != dv_calculado:
        raise ValidationError(f"RUT inválido: el dígito verificador ingresado '{dv}' no coincide.")

    return f"{cuerpo}-{dv}"


def sanitize_person_name(name: str) -> str:
    """
    Sanitiza nombres y apellidos de personas.
    - Soporta apóstrofes legítimos como O'Higgins, D'Angelo, etc.
    - Normaliza apóstrofe tipográfico (’ -> ').
    - Elimina espacios sobrantes y caracteres de control o puntuación suelta al final.
    - Rechaza secuencias SQL maliciosas (; -- /* \x00).
    """
    if not name:
        return ""

    # 1. Normalizar apóstrofes tipográficos a apóstrofe estándar
    texto = name.replace("’", "'").replace("`", "'")

    # 2. Eliminar puntos o signos sueltos en los bordes y normalizar espacios múltiples
    texto = re.sub(r'[\s.]+$', '', texto)  # Quita espacios o puntos finales como en "O'higgin's . "
    texto = re.sub(r'^[\s.]+', '', texto)  # Quita del inicio si existiesen
    texto = re.sub(r'\s+', ' ', texto)     # Colapsa espacios dobles internos

    # 3. Lista de caracteres prohibidos directos (vectores de inyección)
    patrones_peligrosos = [r';', r'--', r'/\*', r'\*/', r'@@', r'char\(', r'nchar\(']
    for patron in patrones_peligrosos:
        if re.search(patron, texto, re.IGNORECASE):
            raise ValidationError("El nombre contiene secuencias o caracteres no permitidos.")

    # 4. Validar que contenga solo letras (incluye acentos, ñ/Ñ), espacios y apóstrofes
    patron_permitido = r"^[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ\s']+$"
    if not re.match(patron_permitido, texto):
        raise ValidationError("El nombre solo debe contener letras, espacios y apóstrofes válidos.")

    # 5. Mayúscula inicial en cada palabra, sin importar cómo se escribió
    return capitalize_person_name(texto)


# Partículas que van en minúscula dentro de un nombre («María de los Ángeles»), salvo al inicio
NAME_PARTICLES = {'de', 'del', 'la', 'las', 'los', 'y', 'e'}


def capitalize_person_name(name: str) -> str:
    """«nefi APABLAZA» → «Nefi Apablaza». Cada palabra parte con mayúscula y el resto va en
    minúscula; las partículas (de, del, la, los, las, y) quedan en minúscula si no van al
    inicio, y tras un apóstrofe de una letra también va mayúscula («o'higgins» → «O'Higgins»)."""
    words = []
    for i, word in enumerate((name or '').split()):
        lower = word.lower()
        if i > 0 and lower in NAME_PARTICLES:
            words.append(lower)
            continue
        parts = lower.split("'")
        out = [parts[0][:1].upper() + parts[0][1:]]
        for part in parts[1:]:
            # O'Higgins, D'Angelo: mayúscula tras «X'»; «Higgin's»: la «s» final queda igual
            out.append(part[:1].upper() + part[1:] if len(out[-1]) == 1 else part)
        words.append("'".join(out))
    return ' '.join(words)