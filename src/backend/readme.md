# Backend de Overol

API REST de Overol, desarrollada con Django y Django REST Framework. Conecta a
personas que necesitan trabajos en el hogar con profesionales; incluye
autenticación, catálogo, solicitudes, centro profesional, asistente y pagos
Webpay Plus exclusivamente en sandbox.

## Requisitos

- Docker Desktop con Docker Compose.
- Solo si trabajas sin Docker para el código: CPython 3.14 (la validación
  actual se hizo con 3.14.8).
- La clave `GEMINI_API_KEY` es necesaria para respuestas reales de Overil.
- En desarrollo, los códigos de recuperación se imprimen en la consola. En
  producción, el envío está integrado con Brevo por API HTTPS; configura
  `EMAIL_BACKEND`, `BREVO_API_KEY` y `DEFAULT_FROM_EMAIL` en Render. El remitente
  debe estar verificado en Brevo. Consulta [`HOSTING.md`](documentacion/HOSTING.md).

Las dependencias Python están en
[`documentacion/requirements.txt`](documentacion/requirements.txt). Ese archivo
fija las versiones de paquetes (incluidos Gunicorn y WhiteNoise, que usa la
imagen Docker), pero no instala Python ni los servicios Docker.

## Puesta en marcha con Docker (recomendado)

Desde `src/overol-front/` (la carpeta que contiene el Compose del proyecto completo):

```powershell
Copy-Item ..\backend\.env.example ..\backend\.env
docker compose up --build
docker compose exec backend python manage.py seed_demo
```

El contenedor aplica las migraciones al arrancar y recarga el servidor al
guardar un archivo. Los comandos de Django se ejecutan con
`docker compose exec backend python manage.py <comando>`. La guía completa está
en [`DOCKER.md`](documentacion/DOCKER.md).

La imagen se define en [`Dockerfile`](Dockerfile): Python 3.14, Gunicorn,
archivos estáticos servidos con WhiteNoise y migraciones al iniciar. Respeta la
variable `PORT` si el proveedor la define (por ejemplo Render).

## Puesta en marcha local (sin Docker para el código)

Ejecuta estos comandos desde la carpeta `backend/` en PowerShell. Aquí Docker
solo levanta la base de datos ([`docker-compose.yml`](docker-compose.yml)), y
`POSTGRES_HOST` debe quedar en `localhost`:

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r documentacion\requirements.txt
docker compose up -d
python manage.py migrate
python manage.py check
python manage.py runserver 127.0.0.1:8000
```

Las dos formas comparten el mismo contenedor de base (`overol_db`) y los mismos
datos.

La API queda en `http://127.0.0.1:8000/api/` y Django Admin en
`http://127.0.0.1:8000/admin/`. La raíz y el panel local de prueba están en
`http://127.0.0.1:8000/local-dashboard/`; este último requiere un usuario staff.

Después de migrar, la base recibe 66 categorías oficiales de oficios y 9
recursos externos de seguridad (videos, canales y playlist de YouTube). Las
migraciones no reemplazan registros preexistentes con el mismo nombre o URL.
Las categorías se consultan desde `GET /api/catalog/categories/`; los recursos
visibles del centro profesional desde `GET /api/professional-center/content/`.

## Capacidades y límites importantes

- La verificación profesional es manual: el profesional carga ambos lados de
  la cédula como JPEG/PNG (hasta 5 MiB) o PDF (hasta 10 MiB); un administrador
  los revisa y autoriza. Los documentos se guardan en almacenamiento privado.
  No se hace OCR.
- La recuperación de contraseña envía un código de seis dígitos por correo.
  En desarrollo, el backend predeterminado imprime el mensaje en la consola;
  en producción usa Brevo por HTTPS. La respuesta genérica `202` no confirma
  entrega. Un fallo del proveedor se informa como `503`.
- Overil usa Gemini para recomendar un oficio del catálogo según el problema
  descrito; no guarda historial ni entrega diagnósticos o pasos de reparación.
  Limita el uso a 10 consultas por usuario/día, 50 globales/día, 5 por hora
  y 30 tokens para clasificar.
- Webpay Plus está configurado para sandbox. El plan profesional inicial cuesta
  $5.000 CLP por un mes y la paga el **usuario cliente** (desde 2026-12); su valor y
  duración se administran en Django Admin.
  La renovación es manual y no hay cobro recurrente.

Configura `GEMINI_API_KEY` en `.env` para probar respuestas del modelo. No
incluyas credenciales privadas en el frontend ni en el repositorio. Antes de
desplegar, reemplaza secretos, desactiva `DEBUG`, restringe CORS y configura
correo, HTTPS, persistencia y acceso al almacenamiento privado.

Para producción, el backend acepta `DATABASE_URL` (tiene prioridad sobre
`POSTGRES_*`) y almacenamiento compatible con S3 mediante las variables `S3_*`:
fotos y certificaciones en un bucket público y cédulas en uno privado. Con
`DEBUG=False` activa cookies seguras y confía en el https del proxy. La
publicación gratuita (Render + Supabase + Streamlit Cloud) está descrita paso a
paso en [`HOSTING.md`](documentacion/HOSTING.md).

**Publicado en:** <https://overol-backend.onrender.com> (API en `/api/`, admin
en `/admin/`), servicio `overol-backend` de Render, con la base y los archivos
en el proyecto `overol` de Supabase. Cada push a `main` que toque `src/backend/`
vuelve a desplegar y aplica las migraciones al arrancar. El plan gratuito no
tiene consola: los comandos de Django contra producción (por ejemplo
`createsuperuser`) se ejecutan desde un PC con
`docker compose run --rm --no-deps -e DATABASE_URL="..." backend python manage.py <comando>`.

## Pruebas y verificaciones

Desde esta carpeta (con Docker, antepón `docker compose exec backend` a cada
comando, ejecutándolo desde `../overol-front/`):

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

Las pruebas Django usan una base temporal y simulan las llamadas externas a
Gemini y Transbank. No equivalen a una llamada real al modelo ni a una compra
sandbox. La última ejecución completa registrada, del 15 de noviembre de 2026,
obtuvo 79 pruebas aprobadas dentro de Docker. El estado de validación más
reciente está fechado en el [reporte de pruebas](documentacion/Postman/reporte_de_pruebas_api_overol.md);
no se debe interpretar el resultado histórico como una ejecución de esta
actualización documental.

Las solicitudes pendientes de visita y los pagos pendientes antiguos se pueden vencer manualmente:

```powershell
python manage.py expire_visit_requests
python manage.py expire_pending_payments
```

En producción, GitHub Actions ejecuta ambos comandos diariamente.

## Documentación

- [Manual técnico integral](documentacion/manual-tecnico-integral-backend.md):
  arquitectura, modelos, configuración, endpoints y límites.
- [Esquema de base de datos](documentacion/esquema-base-datos.md): diagrama ER
  Mermaid derivado de los modelos actuales.
- [Guía frontend/API](documentacion/guia-integracion-frontend-api.md):
  payloads, respuestas, permisos y flujos de integración.
- [Reporte Postman y estado de pruebas](documentacion/Postman/reporte_de_pruebas_api_overol.md):
  conserva por separado los resultados históricos de Postman y la cobertura
  Django actual.
- [Dependencias Python](documentacion/requirements.txt).

Los archivos JSON de la carpeta `documentacion/Postman/` son artefactos de una
ejecución histórica y no representan por sí solos el contrato completo vigente.
