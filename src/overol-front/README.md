# Overol — Front-end (Streamlit)

**Proyecto de Título · DUOC UC · Equipo NXBe**

Overol es una plataforma que conecta a clientes con profesionales de oficios del hogar. Este directorio contiene el **front-end**, hecho en Streamlit. Todos los datos vienen del **backend Django del equipo** (carpeta `backend/` del repositorio), a través de su API REST con JWT. El front no guarda datos propios.

> La versión anterior, que funcionaba sola con SQLite, quedó en el tag `front-modo-local-final`.

**Publicado en:** <https://overol-page.streamlit.app> (Streamlit Community Cloud), conectado a la API de <https://overol-backend.onrender.com/api/>. Se actualiza con cada push a `main` que toque esta carpeta; si no toma los cambios, en <https://share.streamlit.io> → **⋮ → Reboot app**. Cuando un cambio toca también el backend, espera a que Render termine de desplegar antes del Reboot. Configuración en [`DESPLIEGUE.md`](DESPLIEGUE.md) y [`HOSTING.md`](../backend/documentacion/HOSTING.md).

---

## Cómo ejecutarlo

### Con Docker (recomendado)

Desde esta carpeta, con Docker Desktop abierto:

```powershell
Copy-Item ..\backend\.env.example ..\backend\.env
docker compose up --build                                  # base + backend + front
docker compose exec backend python manage.py seed_demo     # usuarios de demostración, una vez
```

El front queda en `http://localhost:8501` y se recarga solo al guardar un archivo de esta carpeta. Si solo quieres la API en Docker y el front en tu PC, usa `docker compose up -d db backend` y luego `python app.py`.

La guía completa para quien trabaja el front o el backend está en [`DOCKER.md`](../backend/documentacion/DOCKER.md).

### Requisitos (sin Docker)

- **Front:** Python 3.11 o superior, con las dependencias de `requirements.txt` (Streamlit y requests). La imagen Docker usa Python 3.11.
- **Versión de Streamlit: 1.63.0, fijada en `requirements.txt`** (la misma que instala el `Dockerfile`). Es la versión con la que se probaron las suites, el menú lateral y el panel del asistente. Si tu `python` tiene otra versión de Streamlit instalada (por ejemplo, 1.66), instala la fijada (`python -m pip install -r requirements.txt`) o usa con `scripts\demo_api.ps1` un Python que la tenga (`OVEROL_FRONT_PYTHON`). Ver la nota sobre el CSS en «Reglas que conviene saber».
- **Backend:** Python 3.12 o superior (Django 6.1; validado con 3.14), Docker Desktop para Postgres/PostGIS y un archivo `backend/.env` creado desde `backend/.env.example`.

```bash
pip install -r requirements.txt
```

### Con el script (Windows)

```powershell
cd "src\overol-front"
powershell -ExecutionPolicy Bypass -File scripts\demo_api.ps1             # backend + front
powershell -ExecutionPolicy Bypass -File scripts\demo_api.ps1 -DemoListo  # además prepara a los profesionales de demo
```

El script:
1. Comprueba Docker y levanta Postgres/PostGIS con `docker compose up -d`.
2. Crea el entorno del backend si no existe (fuera de la carpeta `backend/`) e instala sus dependencias si faltan.
3. Aplica las migraciones y carga los datos de demostración (`seed_demo`).
4. Abre el servidor del backend en una ventana aparte, espera a que la API responda y arranca el front en `http://localhost:8501`.

Si algo no está listo, se detiene con un mensaje.

Con `-DemoListo`, deja a `profesional1` a `profesional3@demo.overol.cl` con horario (09:00–18:00) y un mes de suscripción. Sin eso, el catálogo queda vacío, porque `seed_demo` todavía no lo hace.

| Variable opcional | Por defecto |
|---|---|
| `OVEROL_FRONT_PYTHON` | `python` del PATH |
| `OVEROL_BACKEND_PYTHON` | `py -3.12` (solo para crear el entorno del backend) |
| `OVEROL_BACKEND_DIR` | `backend` junto a `app.py`; si no existe, `..\backend` (carpeta hermana en `src`) |
| `OVEROL_BACKEND_VENV` | `%LOCALAPPDATA%\Overol\backend_venv` |

### A mano

```powershell
# Backend (carpeta backend del repositorio)
docker compose up -d
python -m pip install -r documentacion\requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000

# Front (otra ventana, carpeta "overol-front")
python app.py
```

`app.py` levanta Streamlit por sí mismo. También funciona `streamlit run app.py`: `app.py` detecta que ya corre dentro de Streamlit y no abre una segunda instancia. `OVEROL_STREAMLIT_STARTED=1` fuerza ese comportamiento. El front busca la API en `http://127.0.0.1:8000/api/`; se cambia con `OVEROL_API_URL`.

La configuración del front sale de variables de entorno, leídas en `core/config.py` (`OVEROL_API_URL`, `OVEROL_API_TIMEOUT`, `OVEROL_MODO_DEMO`, `OVEROL_COOKIE_SECURE`). `.streamlit/config.toml` viene preparado para producción (sin abrir el navegador, sin menú de desarrollador ni botón «Deploy»). Para publicarlo en un servidor, ver `DESPLIEGUE.md`.

### Variables del backend que importan al front (`backend/.env`)

- **`PAYMENT_RESULT_URL=http://localhost:8501/`:** es la dirección a la que vuelve Webpay después de pagar la suscripción. El valor por defecto apunta a otro front.
- **Clave de Gemini:** solo hace falta para las respuestas reales del asistente Overil. Sin ella, el asistente avisa que no está disponible y todo lo demás funciona.

---

## Usuarios de demostración

Los crea `python manage.py seed_demo`. La contraseña de todos es `OverolDemo123!`. Con `OVEROL_MODO_DEMO=1` (lo define `scripts\demo_api.ps1`), la pantalla de ingreso muestra un desplegable «Cuentas de demostración» con botones que completan estos datos. Sin esa variable (producción) no aparecen ni la lista ni la clave.

| Rol | Correo |
|---|---|
| Administrador | admin@demo.overol.cl |
| Cliente | cliente1@demo.overol.cl, cliente2@demo.overol.cl |
| Profesional | profesional1@demo.overol.cl, profesional2@demo.overol.cl, profesional3@demo.overol.cl |

---

## Qué puede hacer cada rol

| Rol | Pantallas |
|---|---|
| Visitante | Portada con buscador, franja de confianza, pasos y destacados, catálogo con tarjetas anónimas, perfil público sin datos personales, registro e ingreso |
| Cliente | Inicio, Buscar profesionales (oficio, especialidad, comuna, palabra clave con resultados en vivo y filtro «Urgente»), solicitar visita, Mis solicitudes (cancelar, confirmar, evaluar, reclamar, soporte), Mis reclamos, Suscripción con Webpay, Notificaciones, Mi perfil, **Soporte**, Quiénes somos y asistente Overil |
| Profesional | Solicitudes (aceptar, rechazar con motivo, cancelar, finalizar, calificar al cliente, soporte), Notificaciones, Mi perfil (datos, vista pública con reputación, oficios con especialidades y certificación, fotos de trabajos, tarifa), Cobertura (días, horario, comunas), Urgencias (apartado, strikes y apelaciones), Verificación (cédula y mensajes), Reclamos, Desarrollo profesional, **Soporte**, Quiénes somos y asistente Overil |
| Administrador | **Indicadores** (KPI y gráficos), Verificación (ver la cédula, aprobar o rechazar), Usuarios (estado de cuentas), **Moderación** (comentarios y sanciones), Reclamos (mediar y resolver), Urgencias (strikes y apelaciones), **Contenidos** (centro profesional), **Trazabilidad** (bitácora), **Soporte** (bandeja con filtros, «En revisión» y conversación) y Quiénes somos |

### Reglas que conviene saber

- **Sesión persistente** («Mantener mi sesión iniciada», 7 días): la cookie lleva un identificador aleatorio y el token de renovación cifrado con `OVEROL_SESSION_SECRET` (`core/session.py`). Así la sesión sobrevive a recargar la página y a un reinicio del servidor mientras esa clave no cambie. Detalle en `DESPLIEGUE.md`.
- **Bloqueo:** tras 3 claves incorrectas, el backend bloquea la cuenta 5 minutos. El front muestra cuántos faltan.
- **Recuperar la contraseña:** en dos pasos. El backend envía un código de 6 dígitos (en desarrollo se imprime en la consola de `runserver`) y con él se elige la contraseña nueva.
- **Profesionales en el catálogo:** aparecen si están **verificados** y disponibles. Para enviarles una solicitud, el **cliente** necesita una **suscripción vigente** ($5.000 al mes, pagada con Webpay en modo de pruebas).
  - Para solicitar una visita, además deben tener horario y al menos una especialidad en el oficio elegido.
  - Hoy solo Gasfitería, Electricidad y Cerrajería tienen especialidades en el backend.
- **Cobros:** Overol solo cobra la suscripción mensual de los usuarios (clientes). Los clientes le pagan la visita directamente al profesional; la tarifa del perfil es informativa y Overol no cobra comisión por los servicios.
- **Webpay (solo suscripción):** al volver de Webpay, el front consulta el estado real del pago; no confía en el parámetro de la URL. Si no marcaste «Mantener mi sesión», te pide ingresar antes de mostrar el resultado.
- **Navegación:** las secciones están solo en el menú lateral izquierdo (abierto en escritorio; en celular se abre con el botón «Menú»). La sección actual va en ámbar.
- **Oficios de la portada:** los 54 oficios vigentes de la lista del equipo, agrupados en 6 categorías (`core/oficios.py`). Cada uno lleva al catálogo filtrado por ese oficio; todos existen en el catálogo oficial del backend.
- **Oficios retirados:** `OFICIOS_EXCLUIDOS` en `core/oficios.py` es la lista central de oficios que Overol ya no ofrece (la categoría «Cuidado de personas y mascotas», Aseo, Costurera, Decoración, Citófono y videoportero, Guardia y Técnico de consolas). El front los oculta en la portada, el filtro y la búsqueda del catálogo, el registro y los oficios del profesional aunque el backend los siga devolviendo; un profesional que solo tenga oficios retirados no aparece en el catálogo y una solicitud antigua se muestra con «(oficio retirado)». Para devolver uno, basta con quitarlo de esa lista.
- **Asistente Overil:** se abre con el círculo fijo del borde derecho, en todas las secciones, y el chat aparece en un panel lateral derecho (se cierra con la X o con el círculo). Funciona para clientes y profesionales con sesión; sin sesión, el panel pide iniciar sesión. La conversación vive solo en la sesión y se mantiene al cambiar de sección.
  - **Qué hace:** recomienda el oficio del catálogo para un problema del hogar y responde preguntas sobre la página: suscripción, urgencias, strikes, verificación, cómo pedir, soporte y otras. No da instrucciones de uso de artefactos ni inventa oficios.
  - **Oficio que no existe:** responde «No puedo ayudarte con eso…» y muestra el botón «Enviar ticket a soporte». El botón abre *Soporte* con un borrador (`NEW_TRADE`) que la persona revisa antes de enviar.
  - **Animación:** las respuestas se escriben con un efecto de máquina de escribir, precedido de tres puntos de «escribiendo».
  - **Sugerencias:** el chat vacío muestra cuatro chips de ejemplo según el rol (`SUGERENCIAS` en `views/assistant.py`).
  - **Privacidad:** el texto se procesa con un servicio de Google, así que no hay que escribir datos personales.
  - **Límites:** 5 consultas por hora, 10 al día por usuario y 50 al día en total. Las preguntas sobre la página y los saludos no cuentan.
- **Soporte** (`views/support.py`): clientes y profesionales crean tickets con categoría y ven el hilo de cada uno.
  - Categorías: consulta general, problema con una solicitud, agregar un oficio, cuenta y pagos.
  - En el hilo se puede responder; una respuesta reabre el ticket.
  - Las apelaciones de strikes se envían desde *Urgencias*, no desde aquí.
  - El admin ve la bandeja con filtros por estado (abiertos, en revisión, resueltos, todos) y por categoría, y los datos del usuario. Puede marcar un ticket abierto como «En revisión» (y devolverlo a «Abierto»), responder en la conversación o resolverlo.
- **Moderación (admin):** la vista «Requieren revisión» muestra los comentarios que conviene mirar: reportados, con trato ≤ 2 o con palabras ofensivas (marcadas en la tarjeta). «Todos» muestra el resto. Hay filtros por quién escribe (cliente o profesional) y por visibilidad, y un buscador de texto. El admin oculta o vuelve a mostrar un comentario con motivo y puede sancionar al autor (suspender, bloquear o desactivar su cuenta) desde la misma tarjeta. Las marcas solo orientan; decide el admin.
- **Indicadores (admin):** datos de `GET /api/auth/admin/stats/`.
  - Una fila de KPI: usuarios, profesionales verificados, solicitudes y suscripciones activas.
  - Barras semanales de las últimas 12 semanas (la actual en tono más claro).
  - Barras de oficios más pedidos y de solicitudes por estado.
  - Medidores de estado de cuentas y verificación, y resumen de soporte y reclamos.
- **CSS atado a Streamlit 1.63.0:** Streamlit no tiene un panel lateral derecho nativo. El círculo y el panel del asistente son contenedores con key (`st-key-overil_fab`, `st-key-overil_panel`) que `style.css` fija a la pantalla, y el CSS del panel, del menú lateral, de la grilla de oficios y de los campos usa la estructura HTML de esa versión (`data-testid` como `stLayoutWrapper`, `stHorizontalBlock`, `stColumn`, `stChatInput`, `stExpandSidebarButton`, `stTextInputRootElement`). Antes de subir la versión de Streamlit, revisa estas pantallas en el navegador (y con las capturas a 390, 768 y 1366 px).
- **Diseño:** los colores, tipografías, espacios, radios y sombras son variables en `:root` de `style.css` (marino con acento ámbar `#D97706`, grises fríos y colores de estado con contraste AA). Las fuentes Inter (texto) y Manrope (títulos) se cargan desde Google Fonts y se declaran también en `.streamlit/config.toml`; sin internet se usan las fuentes del sistema. La interfaz no usa emojis (solo el logo 🦺); los íconos son los Material de Streamlit y los dibujos (avatar, marcas de la línea de tiempo) son CSS. Los estados de una solicitud se muestran con una línea de tiempo (Enviada → Aceptada → Trabajo realizado → Finalizada).
- **Vencimiento de solicitudes:** el front muestra el plazo que entrega el backend (`expires_at`); por defecto son 72 horas desde la creación. El backend vence la solicitud según ese campo y avisa a ambas partes.
- **Panel del admin:** «Verificación» lista los profesionales pendientes (paginada, 10 por página) con su detalle, la cédula y aprobar o rechazar con motivo; «Usuarios» lista las cuentas (20 por página), muestra una y cambia su estado con motivo obligatorio y confirmación. Si el backend responde 403, la pantalla lo avisa sin romperse. «Contenidos» agrega, edita, oculta y vuelve a publicar los contenidos del centro profesional (filtros por módulo y visibilidad; ocultar no borra). «Trazabilidad» muestra la bitácora de acciones de los administradores en una tabla paginada (20 por página) con filtros por acción, cuenta afectada y fechas. Ya no quedan pantallas ocultas en `PANTALLAS_PENDIENTES_API`.
- **Oficios del profesional:** las especialidades que se guardan **reemplazan** a las del oficio (así funciona el backend); quitarlas todas va en un PATCH aparte con `[]`. Como `GET /me/trades/` no trae las especialidades, el front las marca desde el perfil público; si el profesional aún no está en el catálogo, se explica y el campo vacío las conserva. La certificación de cada oficio es un PDF, JPG o PNG de hasta 5 MB.
- **Fotos de trabajos:** hasta 3 por profesional (JPG o PNG, 5 MB cada una), en «Mi perfil → Fotos de trabajos». Se ven en el perfil público junto con las certificaciones.
- **Archivos del backend:** fotos y certificaciones llegan con URL relativa (`/media/...`); el front las completa con el dominio de `OVEROL_API_URL`. En producción, el backend sirve `/media/` para archivos locales y usa el bucket público si está configurado. Las cédulas permanecen privadas y no se sirven por esa ruta.
- **Suscripción:** la paga el **usuario cliente** ($5.000 al mes) desde «Suscripción». Sin ella puede buscar y ver perfiles, pero el formulario de solicitud le pide contratarla. Los profesionales no pagan suscripción.
- **Urgencias:** el cliente filtra con «Urgente» y puede marcar la solicitud como urgente (sin fecha ni horario). El profesional activa el apartado en «Urgencias», donde ve sus strikes y los apela (abre un ticket de soporte). Tiene 3 horas para aceptar una urgencia; si vence sin aceptarla recibe un strike y con 3 queda suspendido 1 mes. El admin gestiona strikes y apelaciones en «Urgencias».
- **Calificaciones:** el comentario es obligatorio, tanto del cliente como del profesional.
- **Nombres:** nombre y apellido solo admiten letras, espacios y apóstrofes («Ana María», no «Ana-María»). El backend los guarda con mayúscula inicial («María de la Fuente»).
- **Comunas:** el formulario usa las 52 comunas de la Región Metropolitana (`COMUNAS` en `core/constants.py`).
- **Volver:** el perfil de un profesional abierto desde la búsqueda, el detalle de una cuenta y el de una verificación tienen un único botón «Volver» arriba.
- **Enlace directo:** `?profesional=ID` abre el perfil de ese profesional para visitantes y clientes; a profesionales y administradores se les descarta.

Lo que falta en el backend está detallado en `PEDIDO_BACKEND_PARA_NEFI.md`, un documento del equipo que no está en el repositorio.

---

## Estructura

```
overol-front/
├── app.py                  Arranque, sesión, vuelta de Webpay y enrutamiento por rol
├── style.css               Estilos
├── requirements.txt        Dependencias del front (versiones fijas)
├── Dockerfile · .dockerignore  Imagen para publicar el front (ver DESPLIEGUE.md)
├── DESPLIEGUE.md           Variables de entorno, contenedor, https y checklist de publicación
├── .streamlit/config.toml  Tema claro y ajustes de producción
├── core/
│   ├── config.py           Variables de entorno del front (único lugar que las lee)
│   ├── oficios.py          Oficios de la portada por categorías (nombre visible y del backend)
│   ├── constants.py        Comunas, oficios destacados, roles y pantallas pendientes
│   ├── api_client.py       Cliente HTTP del backend (JWT con renovación, errores legibles, archivos)
│   ├── session.py          Usuario actual (/auth/me/) y sesión persistente de 7 días
│   ├── catalog_api.py      Catálogo, perfiles públicos y búsqueda por palabra clave
│   ├── requests_api.py     Solicitudes, disponibilidad, valoraciones y reclamos
│   └── security.py         Validaciones de RUT, correo, teléfono y contraseña
├── assets/                 Logo de Overol en los colores de la página (overol-logo.png, versión liviana -web, sin fondo -claro) e ícono de pestaña; QR de la página
├── ui/
│   ├── brand.py            Logo e ícono de la marca, incrustados en la página
│   ├── components.py       Componentes visuales, notificaciones, soporte y mensajes flash
│   ├── profile.py          Perfiles con estructura tipo LinkedIn
│   └── hold_button/        Botón de confirmación por presión sostenida
├── views/
│   ├── home.py · about.py · visitor.py
│   ├── auth.py             Ingreso, registro y recuperación de contraseña
│   ├── shared.py           Perfil personal, perfil del profesional y solicitud de visita
│   ├── client.py           Vistas del cliente
│   ├── professional.py     Vistas del profesional
│   ├── admin.py            Vistas del administrador
│   ├── payments.py         Webpay de la suscripción: formulario de pago y vuelta
│   │   ├── support.py          Zona de soporte (cliente/profesional) e hilo de tickets compartido con el admin
└── assistant.py        Asistente Overil (círculo flotante, panel derecho, animación y botón de ticket)
├── tests/                  Pruebas AppTest con un backend simulado y pruebas manuales
├── scripts/demo_api.ps1    Arranque de la demo
├── scripts/generar_logo.py Vuelve a generar los PNG del logo en assets/ (necesita Pillow y las fuentes de Windows)
└── scripts/generar_qr.py   QR de https://overol-page.streamlit.app/ (assets/overol-qr.png y overol-qr-simple.png; necesita `pip install segno`)
```

## Pruebas

- **Automáticas:** `python tests/correr_pruebas.py` (21 suites, 603 verificaciones al 02/12/2026). Usan una imitación en memoria del backend (`tests/backend_simulado.py`), así que no hace falta tenerlo encendido. Detalle en `tests/README.md`.
- **Manuales contra el backend real:** `tests/PRUEBAS_MANUALES.md`.

> Prototipo académico: las credenciales de demostración y los datos de ejemplo son ficticios y no deben usarse en producción. Webpay funciona en modo de pruebas (sandbox).
