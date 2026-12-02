# Guía de integración del frontend con la API de Overol

Esta guía es el contrato práctico para integrar una aplicación frontend con las
rutas HTTP que el backend expone actualmente. Describe autenticación, formatos,
permisos, ejemplos de payloads, respuestas, flujos y errores conocidos. Se
contrasta con las vistas, serializers, modelos y rutas de la implementación;
siempre que cambie el backend, se debe actualizar esta guía junto con sus pruebas.

> **Fuente del contrato:** este documento refleja la implementación existente,
> no una API futura ni una especificación OpenAPI generada. Si una capacidad no
> aparece en las rutas documentadas, no se debe asumir que existe.

## 1. Datos de conexión

| Entorno | Base URL de ejemplo |
|---|---|
| Desarrollo local | `http://127.0.0.1:8000` (`python manage.py runserver`) |
| Producción (Render) | `https://overol-backend.onrender.com` |
| Frontend publicado (Streamlit Cloud) | `https://overol-page.streamlit.app` |

El plan gratuito de Render duerme el servicio tras un rato sin tráfico: la
primera llamada puede tardar 30–60 s. El frontend Streamlit lee la base URL de
`OVEROL_API_URL` (por defecto `https://overol-backend.onrender.com/api`).

Todas las rutas REST de este documento comienzan con `/api/`. Ejemplo: la ruta
`POST /auth/token/` se consume como
`POST http://127.0.0.1:8000/api/auth/token/`.

- Usar JSON (`Content-Type: application/json`) en operaciones con cuerpo JSON.
- Las respuestas de fecha/hora se serializan como valores ISO 8601. Las fechas
  de visita usan `YYYY-MM-DD`; las horas usan `HH:MM`; timestamps incluyen zona
  horaria.
- Enviar cantidades CLP sin separador de miles. Los importes de pagos aparecen
  serializados como string decimal, por ejemplo `"10000"`.
- Los parámetros de query se envían en URL-encoding. Los IDs son enteros.
- No llamar APIs de terceros desde el navegador usando secretos. En particular,
  `GEMINI_API_KEY`, secretos Django y credenciales Transbank son exclusivos del
  backend.

## 2. Autenticación y convenciones para el cliente HTTP

### JWT

Para obtener tokens:

```http
POST /api/auth/token/
Content-Type: application/json

{"email":"cliente@example.cl","password":"..."}
```

Respuesta `200`:

```json
{
  "refresh": "<refresh-jwt>",
  "access": "<access-jwt>"
}
```

El access token vence en 15 minutos y el refresh en 7 días. El refresh se rota:
al renovarlo, reemplazar **ambos** tokens por los recibidos.

```http
Authorization: Bearer <access-jwt>
```

Toda operación protegida debe incluir esa cabecera. La falta de token suele
responder `401`; un usuario autenticado sin rol o permiso suele recibir `403`.
No usar `POST /api/auth/login/` para obtener JWT: esa ruta crea una sesión Django
y devuelve `{id,email,role}`; el flujo pensado para frontend/API es `/token/`.
No mezclar autenticación por cookie de sesión y autenticación por bearer en el
mismo cliente sin un diseño explícito de CSRF/sesión.

### Renovar, verificar y revocar

| Método y ruta | Cuerpo | Respuesta |
|---|---|---|
| `POST /api/auth/token/refresh/` | `{"refresh":"<refresh-jwt>"}` | `200` con nuevo `access` y refresh rotado. |
| `POST /api/auth/token/verify/` | `{"token":"<jwt>"}` | `200` si el token es válido; error de autenticación si no. |
| `POST /api/auth/logout/` | `{"refresh":"<refresh-jwt>"}` | `204` sin cuerpo; revoca el refresh. |

Tras `logout`, descartar access y refresh localmente. Un access token ya emitido
no se envía al endpoint de logout y puede seguir siendo válido hasta expirar.
El endpoint de cambio de contraseña tampoco revoca por sí mismo los JWT ya
emitidos; el frontend debe cerrar la sesión local y revocar el refresh conocido
si aún es válido.

Tras tres intentos fallidos de inicio de sesión, la cuenta se bloquea por cinco
minutos. La respuesta es `429` y puede incluir `retry_after` en segundos; el
cliente no debe reintentar antes de ese tiempo.

### Ejemplo JavaScript con `fetch`

```js
const API_BASE_URL = "http://127.0.0.1:8000/api";

async function apiRequest(path, { accessToken, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });
  if (response.status === 204) return null;

  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("application/json")
    ? await response.json()
    : await response.text();
  if (!response.ok) {
    const error = new Error(
      typeof body === "object" ? body.detail || "Error de API" : body
    );
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}
```

No enviar `Content-Type: application/json` al usar `FormData`: el navegador debe
construir el `boundary`. El almacenamiento de JWT debe seguir la política de
seguridad del frontend; preferir cookies `HttpOnly`, `Secure`, `SameSite` si la
arquitectura lo permite. No guardar tokens en logs ni incluirlos en URLs.

### Errores generales

La forma de error depende del endpoint y del tipo de validación. DRF suele
responder JSON, pero no todos los errores comparten un esquema:

```json
{"detail":"No tienes permiso para esta operación."}
```

o errores agrupados por campo:

```json
{"visit_date":["La fecha no puede estar en el pasado."]}
```

El cliente debe tolerar `detail` como texto y objetos/listas de errores de
campo. No asumir que toda respuesta no exitosa contiene `detail`. Códigos más
frecuentes:

| Código | Tratamiento recomendado |
|---|---|
| `400` | Mostrar validación y conservar los valores del formulario. |
| `401` | Intentar una sola renovación si el refresh sigue vigente; si falla, cerrar sesión. |
| `403` | Mostrar falta de permiso/rol; no repetir la petición automáticamente. |
| `404` | El recurso no existe o no es visible para este usuario. |
| `409` | Estado de negocio incompatible (por ejemplo, transición no permitida o pago duplicado); actualizar datos antes de reintentar. |
| `429` | Esperar antes de reintentar; el endpoint puede incluir `Retry-After`. |
| `502` / `503` | Falla temporal de un proveedor externo; ofrecer reintento controlado. |

Para evitar solicitudes duplicadas por doble clic, deshabilitar el botón
correspondiente mientras se procesa una operación de creación/acción/pago.

## 3. Registro, cuenta y perfil

Todas las rutas siguientes usan `/api/auth/`.

### Registrar cliente

`POST /register/` es público. Todos los siguientes campos son parte del contrato:

| Campo | Tipo | Requerido | Notas |
|---|---|---:|---|
| `email` | string | Sí | Correo único; identificador de login. |
| `first_name`, `last_name` | string | Sí | Nombres normalizados por el backend. |
| `rut` | string | Sí | RUT chileno válido; formato normalizado/validado con módulo 11. |
| `password` | string | Sí | Mínimo 8 caracteres y validadores Django. |
| `role` | string | Sí | `CLIENT` o `PROFESSIONAL`; nunca `ADMIN`. |
| `privacy_policy_accepted` | boolean | Sí | Debe ser `true`. |
| `privacy_policy_version` | string | Sí | Máximo 30 caracteres. |
| `username` | string | No | Si falta, se usa el email. |
| `phone`, `address`, `commune` | string | No | Datos de contacto; dirección obligatoria para profesional. |

Ejemplo:

```json
{
  "email":"cliente@example.cl",
  "first_name":"Ana",
  "last_name":"Prueba",
  "rut":"12345678-5",
  "phone":"+56912345678",
  "address":"Av. Ejemplo 123",
  "commune":"Santiago",
  "role":"CLIENT",
  "password":"CambiarClaveSegura123!",
  "privacy_policy_accepted":true,
  "privacy_policy_version":"2026.1"
}
```

Respuesta `201`:

```json
{"id":12,"email":"cliente@example.cl","role":"CLIENT"}
```

Errores comunes: email/RUT duplicado o inválido, contraseña débil, rol no
permitido o falta de aceptación (`400`).

### Registrar profesional

Usar los campos comunes de registro, `role: "PROFESSIONAL"`, `address` y un
objeto `professional_profile`. Actualmente el backend requiere al menos un
oficio; la cobertura de comunas es opcional. Forma aceptada:

```json
{
  "email":"profesional@example.cl",
  "first_name":"Pedro",
  "last_name":"Ejemplo",
  "rut":"12345678-5",
  "address":"Av. Ejemplo 123",
  "commune":"Santiago",
  "role":"PROFESSIONAL",
  "password":"CambiarClaveSegura123!",
  "privacy_policy_accepted":true,
  "privacy_policy_version":"2026.1",
  "professional_profile":{
    "coverage_communes":["Santiago","Ñuñoa"],
    "categories":[
      {"category":1,"years_experience":5,"description":"Instalaciones domiciliarias","specialties":[2]}
    ],
    "specialties":[2],
    "bio":"Experiencia en reparaciones domiciliarias",
    "headline":"Gasfíter residencial",
    "visit_fee":"10000",
    "work_days":["lunes","martes","miércoles","jueves","viernes"],
    "work_start":"09:00",
    "work_end":"18:00",
    "is_available":true
  }
}
```

`categories` acepta una lista de IDs o una lista de objetos; el objeto puede
usar `category` como ID o nombre, `years_experience`, `description` y
`specialties` como IDs. Los campos que el backend conserva en el perfil inicial
son `coverage_communes`, `categories`/`trades`, `specialties`, `visit_fee`,
`bio`, `headline`, `contact_preference`, `certifications`, `work_days`,
`work_start`, `work_end`, `is_available`, `service_latitude` y
`service_longitude`. Oficios/especialidades inexistentes no se crean mediante
esta operación; cargar primero el catálogo y enviar IDs existentes.

`contact_preference` se guarda en el usuario para clientes y profesionales.
La cuenta profesional queda con verificación pendiente y no aparecerá en el
catálogo público hasta que un administrador la apruebe (los profesionales no
pagan suscripción). Después del registro, usar el endpoint de [documentos de verificación](#carga-de-cédula-profesional).

### Consultar y modificar el perfil propio

- `GET /me/` devuelve el perfil autenticado.
- `PATCH /me/` modifica parcialmente los campos editables; admite JSON o
  `multipart/form-data`.

Campos recibidos/devueltos: `id`, `email`, `username`, `first_name`,
`last_name`, `phone`, `rut`, `address`, `commune`, `role`, `profile_photo`,
`bio`, `headline`, `visit_fee`, `contact_preference`, `certifications`,
`professional_profile_id`, `verification_status`, `client_rating_avg`,
`request_count`, `completed_services_count`, `rating_count`.
Email, username, nombres, RUT y rol son de solo lectura. Los atributos
profesionales son aplicables si el usuario tiene perfil profesional.

Carga de archivo con `FormData`:

```js
const form = new FormData();
form.append("profile_photo", file); // JPG/PNG, hasta 5 MB
form.append("bio", "Gasfíter residencial");
await apiRequest("/auth/me/", {
  method: "PATCH",
  accessToken,
  body: form
});
```

`profile_photo`: JPG/PNG hasta 5 MB. `certifications`: PDF/JPG/PNG hasta 5 MB.
El resto de campos se puede enviar en el mismo `PATCH`. Las certificaciones por
oficio se adjuntan en el endpoint de oficios descrito abajo. El backend valida
la extensión y el contenido real del archivo; una extensión o formato
incorrectos se rechazan con `400`. Una imagen de cédula privada no es un campo
editable de este endpoint.

### Foto de perfil dedicada

`/api/auth/me/photo/` (JWT, cualquier rol) es la ruta que usa el frontend
Streamlit:

- `GET` devuelve la URL actual o `null`;
- `PUT` sube o reemplaza la foto: `multipart/form-data`, campo `photo`,
  JPG/PNG de hasta 5 MB;
- `DELETE` la quita.

### Carga de documentos de cédula profesional

Los documentos de cédula se cargan por separado del registro y del perfil
público. Las rutas requieren JWT y rol `PROFESSIONAL`.

| Método y ruta | Uso |
|---|---|
| `GET /api/auth/verification/documents/` | Consulta si existe cada lado y el estado de verificación. |
| `POST /api/auth/verification/documents/` | Carga o reemplaza uno o ambos lados con `multipart/form-data`. |

Ejemplo:

```js
const form = new FormData();
form.append("id_card_front", frontFile); // JPEG/JPG o PNG (5 MB) o PDF (10 MB)
if (backFile) form.append("id_card_back", backFile); // opcional en esta petición
const state = await apiRequest("/auth/verification/documents/", {
  method: "POST",
  accessToken,
  body: form
});
```

Los nombres admitidos son `id_card_front` y `id_card_back`; debe incluirse al
menos uno. Se admiten imágenes JPEG/PNG de hasta 5 MB y 25 megapíxeles, o PDF
de hasta 10 MB. Imágenes se validan por formato real, resolución y extensión;
PDF por firma y marca final del archivo. Esta validación no certifica que los
datos del carnet sean legibles o auténticos: la revisión es manual. Enviar el
`FormData` directamente: no establecer manualmente `Content-Type`, para que el
navegador agregue el `boundary`.

Respuesta de `GET` y `POST` (`200`):

```json
{
  "professional_profile_id": 7,
  "verification_status": "PENDING",
  "documents": {
    "front_uploaded": true,
    "back_uploaded": false
  }
}
```

La respuesta no incluye rutas ni URLs de descarga. Al reemplazar cualquier
lado, el perfil vuelve a `PENDING` y debe pasar por una nueva revisión. Un
administrador solo puede aprobar cuando ambos lados estén cargados. Para
revisión, el endpoint administrativo entrega el archivo como descarga privada
(incluidos PDFs). El backend no hace OCR ni extrae datos de la cédula.

### Contraseñas

| Ruta | Cuerpo | Resultado |
|---|---|---|
| `POST /password/change/` (autenticada) | `{"current_password":"...","new_password":"..."}` | `204`; requiere contraseña actual y política Django. El frontend debe cerrar la sesión local, porque el backend invalida la sesión Django, no devuelve tokens nuevos. |
| `POST /password/reset/` (pública) | `{"email":"cliente@example.cl"}` | `202` con mensaje genérico, exista o no el correo. Envía un código al correo registrado. |
| `POST /password/reset/confirm/` (pública) | `{"email":"cliente@example.cl","code":"123456","new_password":"..."}` | `200` al cambiar la contraseña; `400` ante código inválido/vencido/reutilizado o contraseña no permitida. |

El formulario debe solicitar correo, código recibido y nueva contraseña. Enviar
la confirmación:

```js
await apiRequest("/auth/password/reset/confirm/", {
  method: "POST",
  body: JSON.stringify({ email, code, new_password: newPassword })
});
```

El código numérico de seis dígitos se almacena como hash, vence a los 10 minutos,
se invalida después de cinco intentos fallidos y solo puede usarse una vez. Se
permite como máximo un envío por minuto por cuenta; además, el inicio limita a
5 solicitudes por hora y la confirmación a 10 por hora por IP. Las respuestas
no revelan si el correo está registrado. Se aplican los validadores de
contraseña del backend. Al confirmar, se revocan los refresh tokens emitidos
para esa cuenta; los access tokens previos pueden seguir válidos hasta su
expiración (15 minutos como máximo). Manejar `429` sin reintentos automáticos.

En desarrollo el correo puede ir a consola. En producción, la integración
vigente usa Brevo por API HTTPS (`EMAIL_BACKEND=anymail.backends.brevo.EmailBackend`,
`BREVO_API_KEY` y `DEFAULT_FROM_EMAIL` con remitente verificado; ver
[HOSTING.md](HOSTING.md)). El `202` no confirma entrega. Si el proveedor de
correo no está disponible, el endpoint responde `503`; no reintentar en bucle.

### Mensajes de verificación profesional

| Método y ruta | Contrato |
|---|---|
| `GET /api/auth/verification/messages/` | Solo profesional; devuelve array de `{id,professional,message,admin_response,resolved_at,created_at}`. |
| `POST /api/auth/verification/messages/` | Solo profesional; cuerpo `{"message":"..."}`; respuesta `201` del mensaje creado. |

`professional`, respuesta administrativa y timestamps son de solo lectura.
Usar esta ruta para comunicarse respecto de la verificación; no asumir que
envía imágenes o documentos adjuntos.

## 4. Catálogo y búsqueda pública

Estas rutas no requieren JWT.

| Método y ruta | Query | Resultado |
|---|---|---|
| `GET /api/catalog/categories/` | — | Array `{id,name,keywords,home_zones}`; `home_zones` contiene IDs. |
| `GET /api/catalog/specialties/` | `category_id` opcional | Array `{id,name,category_id}`. |
| `GET /api/catalog/zones/` | — | Array `{id,name}`. |
| `GET /api/catalog/communes/` | — | Array JSON de nombres de comunas con profesionales visibles. |
| `GET /api/catalog/professionals/` | filtros y paginación abajo | Resultados paginados. |
| `GET /api/catalog/professionals/{profile_id}/` | — | Perfil profesional visible más `opinions`. |
| `GET /api/professionals/search/` | mismos filtros | Alias de búsqueda. |

Las categorías oficiales de oficios se cargan en la base de datos mediante
migraciones y se administran desde Django Admin. Consultar este endpoint como
fuente de verdad; no duplicar la lista fija en el frontend.

La búsqueda admite filtros combinables:

| Parámetro | Tipo | Efecto |
|---|---|---|
| `keyword` | string | Busca nombre/apellido, oficio, especialidad y palabras clave. |
| `zone_id` | entero | Filtra por zona del hogar asociada al oficio. |
| `category_id` | entero | Filtra por categoría/oficio activo. |
| `specialty_id` | entero | Filtra por especialidad activa. |
| `commune` | string | Filtra por cobertura de comuna. |
| `latitude`, `longitude`, `radius` | decimal, decimal, entero | Deben enviarse los tres juntos. Coordenadas dentro de latitud `[-90,90]` y longitud `[-180,180]`; radios permitidos `1000`, `5000` o `10000` metros. Requiere PostgreSQL/PostGIS. |
| `page` | entero | Página, desde 1. |
| `page_size` | entero | 20 por defecto, máximo 50. |

Ejemplo:

```http
GET /api/catalog/professionals/?keyword=gasfiter&commune=Santiago&page=1&page_size=20
```

La respuesta paginada DRF tiene esta forma:

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 7,
      "name": "Pedro Ejemplo",
      "first_name": "Pedro",
      "last_name": "Ejemplo",
      "specialties": ["Gasfitería domiciliaria"],
      "categories": ["Gasfitería"],
      "visit_fee": "10000",
      "rating_avg": "4.50",
      "verification_status": "APPROVED",
      "trades": [],
      "profile_photo": null,
      "commune": null,
      "bio": "Experiencia residencial",
      "coverage": ["Santiago"],
      "work_days": ["lunes"],
      "work_start": "09:00:00",
      "work_end": "18:00:00",
      "rut": null,
      "address": null
    }
  ]
}
```

El ejemplo ilustra la forma, no datos garantizados. `trades` contiene elementos
con `id`, `category_id`, `category`, `years_experience`, `description` y
`specialties` (`id`, `name`) y `certification` (URL o `null`). `work_photos`
es una lista de objetos `{id,image,created_at}`; `image` es la URL pública de
la foto. `profile_photo` puede ser una URL absoluta o relativa según la
configuración de Django. Los campos `commune`, `rut` y
`address` son `null` para el público; no construir UI suponiendo que estos datos
se exponen.

Detalle añade `opinions`: objetos con `quality`, `punctuality`, `treatment`,
`comment`, `created_at`, `author_name`. Solo profesionales con cuenta activa,
verificación aprobada, `is_available=true` y al menos un oficio activo aparecen
en búsqueda/detalle. Solo se muestran las opiniones visibles (`is_visible`).

## 5. Funciones del perfil profesional autenticado

Solo rol `PROFESSIONAL`, bajo cualquiera de estos prefijos:

- `/api/professionals/me/...`
- `/api/catalog/professionals/me/...`

Las operaciones de disponibilidad y oficios están disponibles con ambos
prefijos; las rutas de fotos de trabajos existen solo bajo
`/api/professionals/me/work-photos/`. Preferir un solo prefijo consistentemente
en el frontend. Las operaciones disponibles:

| Método y ruta | Contrato |
|---|---|
| `GET /api/professionals/me/availability/` | Devuelve `work_days`, `work_start`, `work_end`, `is_available`, `coverage_communes`. |
| `PATCH /api/professionals/me/availability/` | PATCH parcial de los campos anteriores; también acepta `latitude` y `longitude` juntos. |
| `GET /api/professionals/me/trades/` | Array de oficios propios. |
| `POST /api/professionals/me/trades/` | Crea oficio; respuesta `201`. |
| `PATCH /api/professionals/me/trades/{trade_id}/` | Actualiza años, descripción y especialidades. |
| `DELETE /api/professionals/me/trades/{trade_id}/` | Desactiva el oficio; respuesta `204`, no lo borra físicamente. |
| `GET /api/professionals/me/work-photos/` | Lista las fotos propias. |
| `POST /api/professionals/me/work-photos/` | Sube una foto con `multipart/form-data`, campo `image`; máximo tres fotos. |
| `DELETE /api/professionals/me/work-photos/{photo_id}/` | Elimina una foto propia; respuesta `204`. |

Payload de disponibilidad:

```json
{
  "work_days":["lunes","martes","miércoles"],
  "work_start":"09:00",
  "work_end":"18:00",
  "is_available":true,
  "coverage_communes":["Santiago","Ñuñoa"],
  "latitude":-33.4489,
  "longitude":-70.6693
}
```

`work_days` es array de etiquetas de día. La validación de solicitud admite
etiquetas en español/inglés o índices de día, pero se recomienda usar nombres en
español. Coordenadas deben enviarse juntas. La vista comprueba que sean
numéricas y estén en rango; errores de validación se devuelven como `400`.

Crear oficio:

```json
{
  "category_id": 1,
  "years_experience": 5,
  "description": "Reparaciones e instalaciones",
  "specialties": [2, 3]
}
```

Respuesta incluye `id`, `category_id`, `years_experience`, `description`,
`certification`, `certification_verified`, `is_active`. Enviar `certification`
como archivo en `multipart/form-data`; se acepta PDF/JPG/PNG válido de hasta
5 MB. `specialties` se acepta en escritura y es lista de IDs; en `PATCH`,
reemplaza las especialidades asociadas a ese oficio. Deben pertenecer a la
categoría seleccionada. Un profesional no puede crear una segunda relación
para la misma categoría.

Las fotos de trabajos admiten JPG/PNG válido de hasta 5 MB por archivo. El
servidor rechaza contenido inválido, extensiones incompatibles y una cuarta
foto con un mensaje de validación. Al borrar una foto se libera también el
archivo almacenado.

## 6. Solicitudes de visita

Se requiere JWT. `GET /api/requests/` lista solo las solicitudes del usuario:
para cliente, las creadas; para profesional, las recibidas. La respuesta es un
array JSON (este ListAPIView no configura paginación). `POST /api/requests/`
solo está permitido a clientes.

### Crear solicitud

```http
POST /api/requests/
Authorization: Bearer <access>
Content-Type: application/json
```

```json
{
  "professional": 7,
  "specialty": 2,
  "problem_description": "El calefont no enciende y no hay agua caliente.",
  "tentative_schedule": "Sábado por la mañana",
  "visit_date": "2026-11-21",
  "visit_time": "10:00 - 12:00",
  "commune": "Santiago",
  "home_zone": 3,
  "visit_address": "Av. Ejemplo 123"
}
```

Requeridos efectivos: `professional`, `problem_description`, `visit_date`,
`visit_time` y `visit_address`; se debe enviar `trade` o `specialty` (al menos
uno). `specialty` puede inferir el oficio activo del profesional si no se envía
`trade`. `commune` y `home_zone` son opcionales en serializer/modelo; si se
envía comuna y el profesional configuró cobertura, debe estar dentro de ella.
`tentative_schedule` es opcional.

Reglas que el formulario debe anticipar:

- El profesional debe estar aprobado, suscrito, disponible y ofrecer la
  especialidad indicada.
- La fecha no puede estar en el pasado y debe coincidir con `work_days`.
- El profesional debe tener `work_start`/`work_end` configurados.
- `visit_time` debe ser `HH:MM` o un intervalo `HH:MM - HH:MM` dentro del
  horario de atención y con fin posterior al inicio.
- No se permite más de una solicitud `PENDING` del mismo cliente al mismo
  profesional.

Respuesta `201` es el objeto solicitud. Campos principales:

`id`, `client`, `client_name`, `professional`, `professional_name`, `specialty`,
`specialty_name`, `category_name`, `problem_description`, `tentative_schedule`,
`visit_date`, `visit_time`, `commune`, `home_zone`, `visit_address`, `status`,
`rejection_reason`, `cancelled_by`, `cancel_reason`, `client_confirmed_at`,
`professional_confirmed_at`, `completed_at`, `expires_at`, `phone`, `address`,
`contact_commune`, `created_at`.

`client`, estado, datos de rechazo/cancelación y timestamps de ciclo son de solo
lectura. Contacto `phone`, `address`, `contact_commune` viene como `null` hasta
que la solicitud esté aceptada/finalizada/completada; los datos visibles
pertenecen a la contraparte.

### Acciones sobre solicitud

Todas son `POST /api/requests/{id}/{action}/`, devuelven el objeto actualizado,
excepto que ocurra error:

| Acción | Quién | Cuerpo | Reglas |
|---|---|---|---|
| `accept` | Profesional dueño | `{}` | Solo `PENDING`; pasa a `ACCEPTED`. |
| `reject` | Profesional dueño | `{"reason":"No tengo disponibilidad"}` | Motivo requerido, máximo 500; solo `PENDING`. |
| `cancel` | Cliente dueño | `{"reason":"Cambio de planes"}` (opcional) | Solo `PENDING` o `ACCEPTED`; reason máximo 500 al guardar. |
| `cancel_professional` | Profesional dueño | `{"reason":"..."}` | Solo `ACCEPTED`; motivo de 1 a 500 caracteres. |
| `finish` | Profesional dueño | `{}` | Solo `ACCEPTED`; marca que profesional terminó. |
| `confirm` | Cliente dueño | `{}` | Solo `ACCEPTED` o `PROFESSIONAL_FINISHED`; junto a confirmación del profesional completa la solicitud. |

Estados: `PENDING`, `ACCEPTED`, `REJECTED`, `CANCELLED`, `EXPIRED`,
`PROFESSIONAL_FINISHED`, `COMPLETED`, `FORCED_CLOSED`. No codificar el flujo
como un orden de pantalla rígido: cliente y profesional pueden confirmar el
término en distinto orden. Acción inválida generalmente devuelve `409`; rol o
propiedad incorrectos, `403`/`404`.

## 7. Calificaciones, reclamos, soporte, notificaciones y contenidos

Todas las rutas de esta sección requieren JWT. Las listas devuelven arrays JSON
sin paginación configurada, salvo `GET /api/admin/ratings/` y
`GET /api/admin/audit-log/` (ver sección 10).

### Calificaciones

`POST /api/ratings/` crea una calificación:

```json
{"visit":42,"quality":5,"punctuality":4,"treatment":5,"comment":"Buen servicio"}
```

`quality`, `punctuality` y `treatment`: enteros de 1 a 5; `comment` opcional.
Solo las partes de una visita `COMPLETED`, dentro de 30 días de su cierre, y
una calificación por autor/visita. `target` se determina automáticamente como
la contraparte. Respuesta `201`: `{id,visit,quality,punctuality,treatment,comment,created_at}`.

### Reclamos posventa

| Método/ruta | Uso |
|---|---|
| `GET /api/claims/` | Admin ve todos; cliente/profesional ve los reclamos de sus solicitudes. |
| `POST /api/claims/` | Cliente de una visita completada crea reclamo. |
| `POST /api/claims/{id}/respond/` | Profesional dueño responde reclamo abierto. |
| `POST /api/claims/{id}/escalate/` | Una de las partes escala el reclamo. |
| `POST /api/claims/{id}/resolve/` | Admin resuelve. |

Crear:

```json
{"visit":42,"description":"El problema persiste después de la reparación."}
```

Acciones usan cuerpo `{"response":"..."}` para `respond` y
`{"resolution":"..."}` para `resolve`; `escalate` no requiere campos. Respuesta:
`{id,visit,description,professional_response,admin_resolution,status,created_at,resolved_at}`.
Estados: `OPEN`, `PROFESSIONAL_RESPONDED`, `ESCALATED`, `MEDIATED`, `RESOLVED`.
La mediación la registra administración sin cerrar por sí misma el reclamo.
Solo se permite un reclamo por visita completada.

### Tickets de soporte

Clientes y profesionales usan la misma zona de soporte. Un ticket puede ser
general o estar ligado a una solicitud propia.

**Categorías** (`category`):

| Valor | Etiqueta (`category_label`) | Notas |
|---|---|---|
| `GENERAL` | Consulta general | Valor por defecto sin `visit`. |
| `REQUEST` | Problema con una solicitud | Exige `visit`; es el valor por defecto si se envía `visit`. |
| `NEW_TRADE` | Agregar un oficio | Lo propone Overil cuando no hay oficio en el catálogo. |
| `ACCOUNT` | Cuenta y pagos | |
| `APPEAL` | Apelación de strike | Solo la crea el backend desde `/api/urgent/strikes/{id}/appeal/`. |

- `GET /api/tickets/?status=&category=`: admin ve todos; usuario ve los
  propios. Orden `-created_at`. `status`: `OPEN`, `IN_REVIEW`, `RESOLVED`.
- `POST /api/tickets/`:

```json
{"subject":"No puedo cambiar mi foto","description":"Me aparece un error al subirla.","category":"ACCOUNT"}
```

```json
{"visit":42,"subject":"El profesional no llegó","description":"Quedamos a las 10:00."}
```

| Campo | Requerido | Reglas |
|---|---:|---|
| `subject` | Sí | Máximo 160. |
| `description` | Sí | Máximo 500. Se guarda también como primer mensaje del hilo. |
| `visit` | No | ID entero o `null`; la solicitud debe ser del usuario (cliente o profesional), si no `400`. |
| `category` | No | `GENERAL`, `REQUEST`, `NEW_TRADE` o `ACCOUNT`. |

Errores `400`: `REQUEST` sin visita → `{"visit":"Indica la solicitud del
problema."}`; `APPEAL` → «Las apelaciones se envían desde «Urgencias».». Al
crear, todos los administradores reciben la notificación «Nuevo ticket de
soporte».

Respuesta (`201` y listados):

```json
{
  "id": 8, "visit": null, "category": "ACCOUNT", "category_label": "Cuenta y pagos",
  "subject": "No puedo cambiar mi foto", "description": "Me aparece un error al subirla.",
  "response": "", "status": "OPEN",
  "user_name": "Ana Prueba", "user_email": "cliente@example.cl", "user_role": "CLIENT",
  "created_at": "...", "updated_at": "..."
}
```

- `GET /api/tickets/{id}/messages/`: hilo del ticket, array
  `{id, sender, sender_role, body, created_at}` en orden cronológico. Solo el
  dueño o un admin (`403` en otro caso).
- `POST /api/tickets/{id}/messages/` con `{"body":"..."}` (máximo 2000): si
  escribe el usuario, el ticket vuelve a `OPEN` y se notifica a los admins; si
  escribe un admin, el usuario recibe «Nuevo mensaje de soporte».
- `PATCH /api/tickets/{id}/status/` (admin) con `{"status":"OPEN"|"IN_REVIEW"}`.
- `POST /api/tickets/{id}/resolve/` (admin) con `{"response":"..."}`
  requerido: guarda la respuesta, la agrega al hilo, deja `RESOLVED` y notifica
  «Ticket resuelto». Devuelve el ticket.

### Notificaciones

- `GET /api/notifications/`: array propio con `id`, `title`, `message`,
  `related_visit`, `is_read`, `created_at`.
- `POST /api/notifications/{id}/read/`: marca como leída; respuesta del objeto.
  Acceder a notificación ajena da `404`.
- `POST /api/notifications/read-all/`: marca todas las propias como leídas.

### Centro profesional

- `GET /api/professional-center/content/`: solo profesional; array con `id`,
  `title`, `description`, `module`, `url`, `is_external`, `order`. Módulos:
  `TAX`, `SAFETY`, `MANAGEMENT`. Los videos, canales y lista de reproducción
  de seguridad iniciales se cargan desde migraciones y se administran desde
  Django Admin. Abrir los enlaces externos de YouTube; el backend no aloja el
  contenido multimedia.
- `POST /api/professional-center/progress/`: solo profesional:
  `{"content":12}`. `content` es ID del contenido. Respuesta `201` con
  `{id,content,completed_at}`. No se puede duplicar progreso del mismo
  contenido.

## 8. Overil

`POST /api/assistant/chat/`, JWT requerido:

```json
{"message":"La llave del lavaplatos gotea, ¿qué especialista necesito?"}
```

`message` requerido, entre 1 y 1500 caracteres. Respuesta normal o rechazo:

```json
{"reply":"El oficio del catálogo que puede ayudarte es **Gasfitería**. ..."}
```

Si ningún oficio del catálogo calza, la respuesta trae además un borrador de
ticket. El frontend lo muestra como botón y la persona lo revisa antes de
enviarlo con `POST /api/tickets/`; el backend no crea nada por sí solo:

```json
{
  "reply": "No puedo ayudarte con eso: no encontré un oficio ... envía un ticket a soporte ...",
  "ticket": {"category":"NEW_TRADE","subject":"Agregar un oficio al catálogo","description":"<mensaje, máx. 500>"}
}
```

**Orden de decisión del backend** (`apps/assistant/views.py`):

1. **Respuesta fija, sin Gemini** (`_fixed_reply`):
   - un intento de manipulación (`policy.is_injection`) recibe el rechazo
     estándar;
   - las preguntas sobre la página (`knowledge.answer_about_page`) tienen
     respuesta propia. Temas: strikes, urgencias, suscripción y cancelación,
     ser profesional, verificación, cómo pedir, precios, calificaciones, oficio
     faltante, reclamos/soporte/tickets, cobertura, cuenta, privacidad,
     búsqueda, qué es Overol y quién es Overil. La respuesta se ajusta al rol;
   - las preguntas de «cómo se usa/abre/enciende X» sin un término de falla
     reciben «No puedo ayudarte con eso…»;
   - los saludos y agradecimientos de 6 palabras o menos reciben un saludo.
2. **Filtro local** (`policy.inspect_message`): los temas fuera de alcance o
   peligrosos se rechazan sin llamar a Gemini.
3. **Clasificación con Gemini** (`services.answer_message`): el modelo elige un
   oficio del catálogo o `SIN_COINCIDENCIA`. Nunca elige uno «parecido».

Overil no entrega diagnósticos, pasos de reparación, precios ni garantías. No
hay endpoint de historial: el backend no guarda los mensajes.

**Límites:**

| Límite | Valor | Se aplica a |
|---|---|---|
| Throttle DRF `assistant` (`AssistantThrottle`) | 5 por hora por usuario | Solo los mensajes que llegan al filtro o a Gemini. Las respuestas fijas del paso 1 no lo gastan. |
| `ASSISTANT_DAILY_USER_LIMIT` | 10 por usuario al día | Solo las llamadas reales a Gemini (`AssistantDailyUsage`). |
| `ASSISTANT_DAILY_GLOBAL_LIMIT` | 50 al día en total | Solo las llamadas reales a Gemini. |

- `429`: throttle o cuota excedida (`detail`). Mostrar el mensaje y no
  reintentar en bucle.
- `503`: falta `GEMINI_API_KEY` o el proveedor falló.
- El modelo se configura con `GEMINI_MODEL` (por defecto
  `gemini-3.5-flash-lite`); no hay configuración desde el frontend.

## 8b. Apartado urgente y strikes

**Profesional.** `PATCH /api/professionals/me/availability/` acepta
`{"accepts_urgent": true|false}` para entrar o salir del apartado urgente
(`403` si está suspendido o no verificado). El `GET` devuelve además
`accepts_urgent`, `urgent_strikes` (vigentes), `urgent_strike_limit` (3) y
`urgent_suspended_until`.

**Búsqueda.** `GET /api/catalog/professionals/?urgent=true` (también
`/api/professionals/search/`) devuelve solo profesionales con el apartado
activo y sin suspensión. Cada resultado trae `accepts_urgent`.

**Solicitud urgente.** `POST /api/requests/` con `"is_urgent": true`. La fecha
y la hora son opcionales (se usa hoy y «Urgente») y no se valida la agenda del
profesional. El profesional tiene **3 horas** (`expires_at`) para aceptarla;
las normales tienen 72 horas. Cada solicitud devuelve `is_urgent`.

**Strike.** Si una solicitud urgente vence sin que el profesional la acepte, el
backend registra un strike (no hay strike si la rechaza o el cliente la
cancela). Con **3 strikes vigentes** se suspende su apartado urgente por **1
mes** (`urgent_suspended_until`), se desactiva `accepts_urgent` y no puede
reactivarlo hasta que termine. El vencimiento corre al listar o crear
solicitudes, antes de cada acción sobre una solicitud y con
`python manage.py expire_visit_requests`.

- `GET /api/urgent/strikes/` (profesional): `{accepts_urgent, active_strikes,
  strike_limit, suspended_until, strikes: [...]}`.
- `POST /api/urgent/strikes/{id}/appeal/` con `{"message": "..."}`: apela un
  strike; crea un ticket de soporte (`appeal_ticket_id`) y deja
  `appeal_status = "PENDING"`. `409` si ya fue apelado o anulado.

**Administrador** (rol `ADMIN`):

- `GET /api/admin/urgent/strikes/?professional=<perfil>&status=&appeal_status=PENDING`
  lista strikes; con `professional` responde también el resumen.
- `POST /api/admin/urgent/strikes/` con `{"professional": <perfil>, "reason": "..."}`
  agrega un strike (aplica la misma suspensión al llegar a 3).
- `POST /api/admin/urgent/strikes/{id}/revoke/` con `{"reason": "..."}` quita el
  strike (acepta la apelación si había una). Si ese strike causó la suspensión
  vigente, la levanta y los otros strikes de esa suspensión vuelven a estar vigentes.
- `POST /api/admin/urgent/strikes/{id}/reject-appeal/` con `{"reason": "..."}`
  rechaza la apelación y mantiene el strike.

Todas las acciones del admin quedan en `AdminAuditLog` y cierran el ticket de
apelación. `GET /api/auth/admin/accounts/{id}/` incluye `professional_profile_id`
para llegar a los strikes desde una cuenta.

**Calificaciones.** En `POST /api/ratings/` el campo `comment` es
**obligatorio** (cliente y profesional); vacío o solo espacios responde `400`.

## 9. Pagos Webpay Plus (sandbox)

El pago siempre se inicia en backend. El frontend no determina importe, no
confirma autorización y no debe reutilizar un token de Webpay.

### Suscripción del usuario (cliente)

Desde diciembre de 2026 la suscripción mensual la paga el **usuario cliente**, no
el profesional, y cuesta **$5.000 CLP** al mes. Sin suscripción vigente el
cliente puede buscar y ver perfiles, pero `POST /api/requests/` responde `400`
con «Necesitas una suscripción mensual vigente para solicitar visitas.». Los
profesionales aparecen en el catálogo sin pagar suscripción.

- `GET /api/payments/subscription/` (cliente autenticado; otro rol recibe `403`):

```json
{
  "user_id":12,
  "status":"ACTIVE",
  "amount":"5000",
  "plan":{
    "code":"client-monthly",
    "name":"Suscripción mensual de usuario",
    "duration_months":1
  },
  "expires_at":"2026-12-13T23:59:59-03:00",
  "latest_payment":{
    "id":31,"visit_id":null,"professional_profile_id":null,"subscriber_id":12,
    "amount":"5000","buy_order":"ov-...","status":"AUTHORIZED",
    "created_at":"...","updated_at":"..."
  }
}
```

Estados de suscripción: `INACTIVE`, `ACTIVE`, `EXPIRED`. `latest_payment` puede
ser `null`.
`amount` y `plan` describen el plan actualmente activo en la base de datos; el
importe no es una constante del frontend.

- `POST /api/payments/subscription/transbank/` con `{}` inicia un pago del plan
  activo; solo clientes con cuenta activa (`403` para otros roles o cuentas no
  activas, `409` si ya hay un pago pendiente). El cliente no envía monto ni
  duración. Respuesta `201`:

```json
{
  "id":31,
  "visit_id":null,
  "professional_profile_id":null,
  "subscriber_id":12,
  "amount":"5000",
  "buy_order":"ov-...",
  "status":"PENDING",
  "created_at":"...",
  "updated_at":"...",
  "url":"https://webpay3gint.transbank.cl/...",
  "token":"<token-webpay>",
  "environment":"sandbox"
}
```

La migración `payments.0006` desactiva el plan `professional-monthly` ($10.000)
y crea `client-monthly` por $5.000 CLP y un mes. Un administrador puede cambiar
monto/duración desde Django Admin; no existe un endpoint API para modificarlo.
Los datos del plan y su duración se copian a la transacción al iniciarla, así
los pagos pendientes conservan sus condiciones.
Si no hay plan activo, la creación y la consulta responden `503 Service Unavailable`.
Los endpoints `/api/payments/professional-subscription/...` ya no existen.

Navegación a Webpay: crear un formulario HTML y enviarlo por **POST** con
`token_ws` al valor `url` recibido. No navegar con GET ni agregar el token a una
URL. Ejemplo:

```js
function submitToWebpay(url, token) {
  const form = document.createElement("form");
  form.method = "POST";
  form.action = url;
  const input = document.createElement("input");
  input.type = "hidden";
  input.name = "token_ws";
  input.value = token;
  form.append(input);
  document.body.append(form);
  form.submit();
}
```

Transbank vuelve al callback configurado en backend. El backend confirma el
resultado y redirige al `PAYMENT_RESULT_URL` configurado para la aplicación con
query params:

```text
?status=authorized&kind=subscription
```

o `status=rejected`, `status=cancelled` o `status=error`. La UI **no debe
considerar la query string prueba definitiva del pago**. Al volver, consultar
`GET /api/payments/subscription/` con JWT para mostrar vigencia
persistida. La suscripción se renueva manualmente por un mes tras confirmación
exitosa; no hay cobro recurrente.

El callback público que recibe Transbank es
`GET` o `POST /api/payments/transbank/return/`; no debe invocarlo el frontend.
El backend lee los campos `token_ws`, `TBK_TOKEN` y `TBK_ORDEN_COMPRA` desde la
query string o el body, procesa la confirmación o cancelación y redirige al
`PAYMENT_RESULT_URL`.

`visit_fee` solo informa la tarifa del profesional. Los pagos de las visitas
se acuerdan y realizan directamente entre cliente y profesional; Overol no
procesa ese cobro. Los antiguos endpoints `/api/payments/visits/{visit_id}/` y
`/api/payments/visits/{visit_id}/transbank/` no están publicados.

Los pagos de suscripción usan estados `PENDING`, `AUTHORIZED`, `REJECTED` y
`FAILED`. Un pago pendiente dura hasta 30 minutos; no se inicia otro mientras
siga pendiente.

La URL de retorno debe ser accesible desde Transbank para completar la prueba.
`localhost`/`127.0.0.1` no reciben callbacks externos. Este backend está fijado
a sandbox; la suite automatizada simula el SDK y no sustituye una prueba
integrada con Transbank.

## 10. Operaciones administrativas disponibles por API

Son funciones de backoffice; exigen JWT y rol `ADMIN`. La descarga privada
registra el acceso. El frontend de administración debe ocultar estas acciones a
otros roles, pero el backend también valida permiso.

| Método/ruta | Cuerpo / respuesta |
|---|---|
| `GET /api/auth/admin/verifications/` | Lista profesionales con verificación pendiente; admite `page` y `page_size` (máximo 100). |
| `GET /api/auth/admin/verifications/{profile_id}/` | Detalle de cualquier perfil profesional, oficios y presencia de documentos. Para descargar cédula, usar la ruta privada de abajo. |
| `GET, POST /api/admin/verifications/{profile_id}/messages/` | Leer y responder el hilo de verificación sin aprobar ni rechazar. |
| `POST /api/auth/verification/{profile_id}/approve/` | Cuerpo opcional `{"reason":"..."}`; respuesta `{"status":"APPROVED"}`. |
| `POST /api/auth/verification/{profile_id}/reject/` | `{"reason":"Motivo obligatorio"}`; respuesta `{"status":"REJECTED"}`. |
| `GET /api/auth/admin/accounts/?role=&status=&q=` | Filtra usuarios; admite `page` y `page_size` (máximo 100). |
| `GET /api/auth/admin/accounts/{user_id}/` | Consulta datos básicos y estado de una cuenta. |
| `POST /api/auth/admin/accounts/{user_id}/status/` | `{"status":"ACTIVE|SUSPENDED|BLOCKED|DEACTIVATED","reason":"..."}`; devuelve `id` y `account_status`. Cualquier estado distinto de `ACTIVE` deja `is_active=False`, invalida (blacklist) los refresh tokens vigentes y notifica al usuario; queda en la bitácora. |
| `GET /api/auth/admin/stats/` | Indicadores del panel (detalle abajo). Es el que usa el frontend. |
| `GET /api/admin/verifications/{profile_id}/document/?side=front` | Descarga privada como adjunto; `side=front` por defecto o `back`. Requiere rol `ADMIN`; registra el acceso. |
| `GET /api/ratings/?mine=1` o `?visit={id}` | Ratings propios o asociados a una solicitud de la que eres participante. |
| `POST /api/ratings/{id}/report/` | Reporta una valoración de un servicio en que participaste. |
| `GET /api/admin/ratings/` y `POST /api/admin/ratings/{id}/hide/` o `/show/` | Moderación de comentarios (detalle abajo). |
| `GET /api/admin/audit-log/` | Bitácora paginada (`page`, `page_size` ≤ 100). Filtros: `user` (id; acciones sobre esa cuenta), `action`, `from` y `to` (`AAAA-MM-DD`). Del más nuevo al más antiguo. Elementos `{id, administrator, administrator_name, administrator_email, action, reason, target_type, target_id, created_at}`. Fecha inválida → `400`. Lo usa la pantalla «Trazabilidad». |
| `GET /api/admin/stats/` | **Heredado**: `{users, professionals, verified_professionals, requests_by_status, claims_by_status}`. `users` incluye a los administradores. Se mantiene por compatibilidad; el panel usa `/api/auth/admin/stats/`. |
| `GET, POST /api/admin/urgent/strikes/...` | Ver sección 8b. |
| `GET, POST /api/tickets/{id}/messages/` | Conversación del ticket; un mensaje del usuario lo reabre y notifica al admin. |
| `PATCH /api/tickets/{id}/status/` | Admin cambia estado a `OPEN` o `IN_REVIEW`. |
| `POST /api/claims/{id}/mediate/` | Admin comunica una mediación sin cerrar el reclamo. |
| `POST /api/notifications/read-all/` | Marca todas las notificaciones propias como leídas. |
| `GET, POST /api/professional-center/progress/` | Consultar o registrar progreso propio. |
| `GET, POST /api/admin/professional-center/content/` | `GET` lista todo el contenido, también el oculto, con `is_visible` (orden módulo, orden, id). Lo usa la pantalla «Contenidos». `POST` crea `{title, description, module, url, is_external, is_visible, order}`. |
| `PATCH /api/admin/professional-center/content/{id}/` | Edición parcial. |
| `DELETE /api/admin/professional-center/content/{id}/` | No borra: deja `is_visible=false` y responde `204`. Las tres acciones de contenido quedan en la bitácora. |

### Moderación de comentarios

`GET /api/admin/ratings/` está paginado (`page`, `page_size` por defecto 20,
máximo 100) y responde `{count, next, previous, results}`.

| Filtro | Efecto |
|---|---|
| `review=true` | Solo los comentarios que conviene revisar. Entra uno si cumple alguna condición: está reportado, tiene `treatment` ≤ 2, o tiene un término ofensivo. El término se confirma como palabra completa (`apps/visits/moderation.py`), así «trata» no marca «rata». |
| `reported=true\|false` | Reportados por la contraparte. |
| `author_role=CLIENT\|PROFESSIONAL` | Quién escribió. |
| `visible=true\|false` | Visibles u ocultos. |
| `author` | ID del autor. |
| `q` | Texto contenido en el comentario. |

Cada elemento tiene los campos de `RatingSerializer`: `id, visit, quality,
punctuality, treatment, comment, created_at, author, target, trade,
author_name, category, is_visible, is_reported`. A eso suma lo siguiente:

- `report_reason`;
- datos del autor: `author_full_name, author_email, author_role,
  author_account_status`;
- datos del destinatario: `target_full_name, target_email, target_role`;
- `flagged_terms`: lista de términos ofensivos detectados;
- `low_treatment`: booleano.

Las marcas solo orientan: decide el administrador.

`POST /api/admin/ratings/{id}/hide/` o `/show/`, con `{"reason":"..."}`
opcional:

- cambia `is_visible`;
- recalcula el `rating_avg` del profesional;
- registra la acción en la bitácora.

Para sancionar al autor se usa
`POST /api/auth/admin/accounts/{author}/status/`.

### Indicadores (`GET /api/auth/admin/stats/`)

Los conteos de usuarios excluyen a los administradores.

```json
{
  "users": {"total": 40, "clients": 30, "professionals": 10, "new_last_30_days": 6,
            "by_account_status": {"ACTIVE": 38, "SUSPENDED": 2}},
  "professionals": {"verified": 7, "pending": 2, "rejected": 1},
  "subscriptions": {"active": 12},
  "requests": {"total": 55, "urgent": 4, "last_30_days": 9,
               "by_status": {"PENDING": 3, "COMPLETED": 30}},
  "weeks": [{"week_start": "2026-09-14", "new_users": 2, "requests": 4, "urgent_requests": 1}],
  "top_trades": [{"name": "Gasfitería", "total": 20}, {"name": "Otros", "total": 5}]
}
```

- `weeks` trae siempre 12 semanas (lunes a domingo), la última es la actual.
- `top_trades` muestra los 8 oficios con más solicitudes y agrupa el resto en
  «Otros».
- `subscriptions.active` cuenta los clientes con `subscription_expires_at`
  futura.

El backend también contiene operaciones de resolución de reclamos y tickets,
descritas arriba. Las rutas de Django Admin (`/admin/`) y
`/local-dashboard/` (solo staff, para recorrer flujos en local) son páginas
HTML y no forman parte del contrato REST.

## 11. Flujos recomendados del frontend

### Cliente: encontrar profesional y pedir visita

1. Cargar categorías, especialidades y zonas desde endpoints públicos.
2. Buscar profesionales con filtros; conservar el `id` del perfil, no el id de
   usuario.
3. Consultar detalle y mostrar tarifa, horarios y cobertura antes de continuar.
4. Autenticar o registrar cliente y, si no tiene suscripción vigente
   (`GET /api/payments/subscription/`), pagarla por Webpay (sección 9).
5. Crear la solicitud con IDs de profesional/especialidad y fecha/hora
   compatibles con horario/cobertura.
6. Consultar `GET /api/requests/` para refrescar estado. Esperar aceptación
   para mostrar los datos de contacto; el cliente y el profesional acuerdan el
   pago directamente, fuera de Overol.
7. El cliente y el profesional acuerdan el pago directamente. El cliente puede
   calificar tras `COMPLETED`, abrir un reclamo o crear un ticket.

### Profesional: habilitar perfil

1. Registrar rol profesional con cobertura y oficio.
2. Autenticar; obtener `professional_profile_id` y estado de verificación desde
   `GET /api/auth/me/`.
3. Consultar `GET /api/auth/verification/documents/` y subir ambos lados de la
   cédula con `POST /api/auth/verification/documents/`.
4. Configurar disponibilidad, horario y cobertura.
5. Seguir verificación con `GET /api/auth/verification/messages/` y, si
   corresponde, enviar un mensaje.
6. Esperar la aprobación del administrador (el profesional no paga
   suscripción desde diciembre de 2026).
7. Refrescar el perfil. Con verificación aprobada, cuenta activa y
   disponibilidad queda visible en el catálogo.
8. Consultar solicitudes recibidas, actuar sobre ellas y luego marcar
   finalización; el cliente debe confirmar para alcanzar `COMPLETED`.

### Respuesta visual para errores

- Mantener mensajes de validación junto al campo cuando el error corresponde a
  un campo; para errores globales mostrar `detail` o un mensaje genérico.
- En `401`, no descartar el formulario. Renovar una vez y repetir una sola vez
  solo si el endpoint es seguro/idempotente; para un POST de pago/creación no
  repetir sin verificar el estado.
- En callback de pagos, consultar estado real desde la API antes de desbloquear
  beneficios.
- `GET /api/requests/` puede expirar solicitudes pendientes cuando haya pasado
  su `expires_at` (72 horas después de crearse); el listado puede reflejar ese
  cambio de estado.

## 12. Límites de la API que el frontend debe conocer

Estos límites son importantes para no implementar integraciones contra
funciones inexistentes:

1. Los documentos de cédula se cargan y su estado se consulta mediante
   `/api/auth/verification/documents/`. No existe una ruta de descarga para el
   profesional; solo el backoffice puede leer los archivos privados.
2. No hay endpoint para obtener historial de conversación Overil.
3. No hay API de renovación automática, cancelación de suscripción recurrente,
   reembolso o listado general de pagos. La renovación es manual.
4. Los pagos son sandbox y el backend no confirma pagos a partir de datos
   enviados por el cliente.
5. La mayoría de listas no tienen paginación. Las excepciones usan `count`,
   `next`, `previous`, `results`: búsqueda de profesionales, verificaciones y
   cuentas del admin, `admin/ratings/` y `admin/audit-log/`.
6. No existe contrato documentado de OpenAPI/Swagger en la configuración
   actual; esta guía es manual y debe revisarse contra código al cambiar rutas o
   serializers.
7. En desarrollo, CORS permite todos los orígenes solo si no se define una
   lista. Con `DEBUG=False`, CORS queda restringido a
   `CORS_ALLOWED_ORIGINS`; si la lista está vacía, no se permite CORS. La
   aplicación Streamlit llama al backend desde su servidor, por lo que su flujo
   normal no requiere habilitar CORS para el navegador.
8. La carga de foto de perfil existe vía `PATCH /auth/me/`; las certificaciones
   por oficio y las fotos de trabajos tienen rutas propias. No usar ninguna de
   ellas como reemplazo para la carga de cédula privada.

## 13. Checklist de integración y pruebas manuales

- [ ] Configurar base URL por entorno; no incluir claves privadas del backend en
  el bundle del frontend.
- [ ] Registrar cliente, iniciar JWT, consultar `/auth/me/`, renovar y cerrar
  sesión.
- [ ] Verificar expiración/error `401`, rol incorrecto `403` y formulario con
  errores `400`.
- [ ] Probar búsqueda sin resultados, paginación, filtros, perfil y respuesta
  cuando no hay coordenadas/PostGIS.
- [ ] Probar solicitud válida y cada transición con los roles correctos e
  incorrectos.
- [ ] Probar carga de foto de perfil, certificación por oficio, hasta tres
  fotos de trabajos y ambos lados de cédula con
  `FormData`, imágenes inválidas/mayores de 5 MB, PDFs inválidos/mayores de
  10 MB y descarga administrativa privada.
- [ ] Probar inicio de recuperación con correo existente e inexistente y
  confirmar contraseña con código válido, incorrecto, vencido, bloqueado tras
  cinco intentos y ya utilizado.
- [ ] Probar calificación, reclamo, ticket general y ligado a solicitud, hilo
  de mensajes, lectura de notificación (una y todas) y progreso.
- [ ] Probar Overil: pregunta sobre la página (sin gastar cuota), pregunta
  «cómo se usa…», oficio inexistente con borrador de ticket y manejo de
  `429`/`503` sin reintentos agresivos.
- [ ] Como admin: moderar un comentario (ocultar/mostrar), sancionar la cuenta
  del autor y revisar los indicadores.
- [ ] Completar un flujo Webpay sandbox y validar el resultado consultando la
  API, no confiando solo en el redirect.
- [ ] Verificar UI con perfil no verificado, suscripción inactiva/vencida,
  solicitud expirada y pago pendiente.

Para detalles de arquitectura, modelos, seguridad, instalación y pruebas
automatizadas, ver el [manual técnico integral](manual-tecnico-integral-backend.md).
