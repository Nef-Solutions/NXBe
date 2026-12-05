<p align="center">
  <img src="src/overol-front/assets/overol-logo.png" alt="Logo de Overol: tu hogar en buenas manos" width="260">
</p>

<h1 align="center">Overol</h1>

<p align="center">
  <strong>Plataforma web responsiva para encontrar trabajadores de oficios del hogar por especialidad y comuna.</strong><br>
  <em>Tu hogar en buenas manos</em><br>
  Proyecto de Título (Capstone APT122) · DUOC UC · Equipo NXBe
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
  <img src="https://img.shields.io/badge/Django-6.1-092E20?logo=django&logoColor=white" alt="Django 6.1">
  <img src="https://img.shields.io/badge/DRF-3.18-A30000?logo=django&logoColor=white" alt="Django REST Framework">
  <img src="https://img.shields.io/badge/Streamlit-1.63-FF4B4B?logo=streamlit&logoColor=white" alt="Streamlit 1.63">
  <img src="https://img.shields.io/badge/PostgreSQL-PostGIS-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL + PostGIS">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose">
  <img src="https://img.shields.io/badge/estado-en%20desarrollo-yellow" alt="Estado: en desarrollo">
</p>

---

## 📑 Tabla de contenidos

1. [¿Qué es Overol?](#-qué-es-overol)
2. [Problema y solución](#-problema-y-solución)
3. [Usuarios y funcionalidades](#-usuarios-y-funcionalidades)
4. [Sitio publicado](#-sitio-publicado)
5. [Tecnologías](#-tecnologías)
6. [Arquitectura](#-arquitectura)
7. [Estructura del repositorio](#-estructura-del-repositorio)
8. [Documentación por fase](#-documentación-por-fase)
9. [Instalación y ejecución](#-instalación-y-ejecución)
10. [Usuarios de demostración](#-usuarios-de-demostración)
11. [Pruebas](#-pruebas)
12. [API](#-api)
13. [Alcance actual](#-alcance-actual)
14. [Seguridad y privacidad](#-seguridad-y-privacidad)
15. [Equipo](#-equipo)

---

## 🔎 ¿Qué es Overol?

**Overol** es una plataforma web responsiva que conecta a personas que necesitan servicios para el hogar con **trabajadores de oficio** (electricistas, gasfíteres, cerrajeros, carpinteros, pintores y otros).

El cliente puede **buscar, comparar y elegir** a un trabajador según su oficio, especialidad, comuna de cobertura, experiencia, horarios y valoraciones, y luego **solicitar una visita**. Así, los clientes encuentran a un trabajador de confianza con más facilidad y los trabajadores consiguen **más oportunidades laborales**.

## 💡 Problema y solución

### El problema

- Cuando una persona en Santiago tiene un desperfecto en su hogar, muchas veces **no conoce a un trabajador calificado y de confianza**. Contrata con poca información y termina con trabajos mal terminados o cobros excesivos.
- Los trabajadores de oficio solo cuentan con **canales informales** (boca a boca, redes sociales o marketplaces generales), por lo que aceptan trabajos mal pagados o dependen de contratistas que cobran un alto porcentaje.

### La solución

Overol reúne toda la información en una sola plataforma:

1. El cliente **busca** trabajadores de tres formas: por palabra clave, con una lista filtrable por oficio, especialidad y comuna, o con **Overil**, un asistente con inteligencia artificial que le sugiere el oficio adecuado.
2. **Revisa y compara** perfiles: experiencia, certificaciones, fotos de trabajos, horarios, tarifa de visita y valoraciones.
3. **Solicita una visita**. Cuando el trabajador la acepta, ambos se contactan directamente y acuerdan el valor del trabajo.

> **La confianza es el centro del producto:** cada trabajador es verificado y aprobado por un administrador, el RUT nunca se muestra a otros usuarios y clientes y trabajadores **se califican mutuamente** después de cada servicio.

## 👥 Usuarios y funcionalidades

| Rol | ¿Qué puede hacer? |
| :--- | :--- |
| **Visitante** | Ver la portada con buscador, el catálogo de oficios y los perfiles públicos de los trabajadores (sin datos personales ni de contacto). Registrarse e ingresar. |
| **Cliente** | Buscar trabajadores por oficio, especialidad, comuna y palabra clave; usar el asistente Overil; solicitar visitas indicando la zona del hogar (cocina, baño, dormitorio, etc.), cancelarlas y confirmarlas; pagar la **suscripción mensual** ($5.000) para poder solicitar visitas, también **urgentes**; calificar al trabajador y reportar reseñas; hacer reclamos; abrir tickets en la zona de **Soporte** y conversar con el equipo; recibir notificaciones; subir, cambiar o quitar su foto de perfil y editar sus datos (salvo nombre y RUT). |
| **Trabajador** | Lo mismo que el cliente salvo pagar suscripción y solicitar visitas, y además: perfil profesional con descripción, oficios, especialidades, certificaciones visibles en su perfil público y hasta 3 fotos de trabajos (que puede cambiar una por una); definir comunas, días, horarios y **tarifa de visita** (de $0 a $1.000.000 CLP); recibir una notificación con cada solicitud nueva; aceptar o rechazar solicitudes (con motivo), finalizar servicios y calificar al cliente; activar el **apartado urgente** (3 horas para aceptar; 3 strikes lo suspenden un mes, con apelación); usar **Soporte**; acceder al Centro de Desarrollo Profesional. |
| **Administrador** | Ver **Indicadores** con gráficos (usuarios, verificados, solicitudes por semana y estado, oficios más pedidos); revisar y aprobar o rechazar la verificación de los trabajadores (con mensajes); gestionar cuentas; **moderar comentarios** con alertas de mal trato (ocultarlos o mostrarlos y sancionar al autor); mediar y resolver reclamos; gestionar strikes y apelaciones; responder tickets de soporte en una conversación. Administrar los contenidos del Centro de Desarrollo Profesional y revisar la **trazabilidad** (bitácora de acciones de los administradores). |

### Funcionalidades principales

- 🔍 **Tres sistemas de búsqueda:** palabra clave (los resultados se actualizan mientras se escribe), lista con filtros por oficio, especialidad y las **52 comunas de la Región Metropolitana**, y asistente con IA.
- 🤖 **Asistente Overil:** recomienda el oficio del catálogo para un problema del hogar y responde con **respuestas fijas** las preguntas sobre la página (suscripción, solicitudes, urgencias, strikes, tarifas, verificación, calificaciones y reclamos) sin pasar por Gemini. No inventa: si el oficio no existe, ofrece enviar un ticket a soporte para agregarlo.
- 👤 **Perfiles** de cliente y de trabajador con foto y datos editables.
- 📅 **Solicitudes de visita** con estados (pendiente, aceptada, rechazada, cancelada, finalizada y vencida). Si el trabajador no responde en **72 horas**, la solicitud vence y se avisa a ambos.
- ⚡ **Urgencias:** solicitudes sin fecha que el trabajador debe aceptar en 3 horas; si no, recibe un strike.
- 🔔 **Notificaciones** al trabajador cuando recibe una solicitud nueva, y a ambas partes en cada cambio de estado.
- ⭐ **Calificación mutua** entre clientes y trabajadores, con **comentario obligatorio** y opción de reportar una reseña al administrador.
- 🖼️ **Foto de perfil** para clientes y trabajadores, y **tarifa de visita** visible en el perfil del trabajador.
- ✅ **Verificación manual** de trabajadores por parte del administrador; los documentos de identidad se guardan **cifrados**.
- 💳 **Suscripción mensual** del cliente ($5.000) con Webpay Plus (modo de pruebas). Los trabajadores no pagan.
- 🎓 **Centro de Desarrollo Profesional** con contenidos de seguridad laboral.
- 🛟 **Posventa y soporte:** reclamos con mediación, zona de soporte con tickets por categoría y conversación, y notificaciones.
- 🛡️ **Moderación y métricas:** el administrador revisa los comentarios con alertas de mal trato y ve indicadores con gráficos.
- 🔐 **Recuperación de contraseña** con un código de 6 dígitos enviado por correo (Brevo en producción).
- 🍪 **Sesión persistente y cifrada:** al recargar la página la sesión se mantiene hasta que vence o se cierra.
- 📱 **Diseño responsivo**, usable en computador y celular.

## 🌐 Sitio publicado

| Parte | Dirección |
| :--- | :--- |
| Aplicación (front) | <https://overol-page.streamlit.app> |
| API | <https://overol-backend.onrender.com/api/> |
| Panel de administración | <https://overol-backend.onrender.com/admin/> |

> **Nota:** el backend usa un plan gratuito que se "duerme" tras 15 minutos sin uso, así que la primera visita puede tardar hasta un minuto. Cada `push` a `main` vuelve a publicar el sitio. Render tarda unos minutos en desplegar el backend. Después conviene hacer **Reboot app** en Streamlit Cloud para que el front cargue la versión nueva. Más detalles en [HOSTING.md](src/backend/documentacion/HOSTING.md).

## 🧰 Tecnologías

| Capa | Tecnología |
| :--- | :--- |
| Front | [Streamlit](https://streamlit.io/) 1.63 (Python 3.11 o superior) |
| Backend | [Django](https://www.djangoproject.com/) 6.1 + [Django REST Framework](https://www.django-rest-framework.org/) 3.18 (Python 3.14) |
| Autenticación | JWT con `djangorestframework-simplejwt` |
| Base de datos | PostgreSQL con PostGIS |
| Asistente IA | Google Gemini (`google-genai`) |
| Pagos | Transbank Webpay Plus (sandbox) |
| Correo | Brevo vía `django-anymail` |
| Cifrado | `cryptography` (documentos de verificación y sesión del front) |
| Contenedores | Docker y Docker Compose |
| Publicación | Streamlit Community Cloud, Render y Supabase |
| Automatización | GitHub Actions (tarea diaria de vencimiento) |
| Pruebas de API | Postman y pruebas de Django |
| Diseño | StarUML (casos de uso, modelo ER, clases, secuencia y componentes) |

## 🏗️ Arquitectura

```text
┌─────────────────────┐     HTTP + JWT      ┌──────────────────────────┐      ┌────────────────────┐
│  Front (Streamlit)  │ ──────────────────▶ │  API REST (Django + DRF) │ ───▶ │ PostgreSQL/PostGIS │
│  src/overol-front   │ ◀────── JSON ────── │  src/backend             │      └────────────────────┘
└─────────────────────┘                     └──────────────────────────┘
                                               │               │
                                               ▼               ▼
                                          Google Gemini   Webpay Plus
                                           (Overil)        (sandbox)
```

El front **no guarda datos propios**: todo lo obtiene del backend. El backend está organizado en módulos por dominio:

| Módulo | Responsabilidad |
| :--- | :--- |
| `authentication` | Usuarios, roles, perfiles, sesiones, recuperación de contraseña y verificación de trabajadores |
| `catalog` | Oficios, especialidades, zonas del hogar, búsqueda de trabajadores y disponibilidad |
| `visits` | Solicitudes de visita, calificaciones, reclamos, soporte, notificaciones, centro profesional y panel de administración (estadísticas, bitácora y moderación) |
| `assistant` | Overil, asistente que recomienda un oficio del catálogo usando Gemini |
| `payments` | Suscripción mensual del cliente ($5.000) con Webpay Plus (sandbox) |

## 📁 Estructura del repositorio

```text
NXBe/
├── src/
│   ├── backend/                 # API Django: apps, configuración y documentación técnica
│   │   ├── apps/                # authentication, catalog, visits, assistant, payments
│   │   ├── core/                # settings y rutas principales
│   │   └── documentacion/       # manual técnico, esquema BD, Docker, hosting, Postman
│   └── overol-front/            # App Streamlit, Docker Compose completo y pruebas del front
│       ├── views/               # pantallas por rol (visitante, cliente, profesional, admin)
│       ├── core/                # cliente de la API, sesión y configuración
│       ├── ui/                  # componentes visuales y marca
│       ├── assets/              # logo e ícono de Overol
│       └── tests/               # pruebas automáticas y manuales
├── Fase 1/                      # Evidencias grupales e individuales de la Fase 1
├── Fase 2/                      # Evidencias del proyecto, grupales e individuales de la Fase 2
├── Fase 3/                      # Evidencias de la Fase 3
├── .github/workflows/           # Tarea diaria que vence solicitudes y pagos pendientes
└── README.md                    # Este archivo
```

## 📚 Documentación por fase

### Fase 1: Definición del proyecto

| Documento | Tipo |
| :--- | :--- |
| [Informe propuesta para Capstone](Fase%201/Evidencias%20Grupales/Informe%20propuesta%20para%20Capstone.docx) | Grupal |
| [Guía Fase 1: Definición Proyecto APT](Fase%201/Evidencias%20Grupales/1.5_GuiaEstudiante_Fase%201_Definicion%20Proyecto%20APT.docx) | Grupal |
| [Formativa Fase 1](Fase%201/Evidencias%20Grupales/1.4_APT122_FormativaFase1.docx) | Grupal |
| [Presentación del proyecto](Fase%201/Evidencias%20Grupales/PresentacionProyecto.pptx) | Grupal |
| [Autoevaluaciones y diarios de reflexión](Fase%201/Evidencias%20Individuales/) | Individual |

### Fase 2: Desarrollo del proyecto

**Evidencias del proyecto (artefactos ágiles y diseño):**

| Documento | Contenido |
| :--- | :--- |
| [Documento 01: Product Vision](Fase%202/Evidencias%20Proyecto/Documento%2001-Product%20Vision.docx) | Problema, usuarios, necesidades y propuesta de valor |
| [Documento 02: Product Backlog](Fase%202/Evidencias%20Proyecto/Documento%2002-Product%20Backlog.docx) | 47 historias de usuario, criterios de aceptación y estimaciones |
| [Documento 03: Sprint Backlog](Fase%202/Evidencias%20Proyecto/Documento%2003%20-%20Sprint%20Backlog.docx) | Historias comprometidas en cada uno de los 5 sprints, con peso, responsables y estado |
| [Documento 04: Definition of Done](Fase%202/Evidencias%20Proyecto/Documento%2004-Definition_of_Done.docx) | Criterios para dar una historia por terminada |
| [Documento 05: Documento de Diseño](Fase%202/Evidencias%20Proyecto/Documento%2005%20-%20Documento%20de%20Dise%C3%B1o.docx) | Casos de uso, modelo ER, clases, 47 diagramas de secuencia y componentes |
| [Documento 06: Arquitectura, Requisitos No Funcionales e Innovación](Fase%202/Evidencias%20Proyecto/Documento%2006%20-%20Arquitectura%2C%20Requisitos%20No%20Funcionales%20e%20Innovaci%C3%B3n.docx) | Arquitectura y comunicación entre servicios, diseño Docker, requisitos no funcionales, pruebas e innovación |
| [Retrospectiva 09/10/2026](Fase%202/Evidencias%20Proyecto/Retrospectiva09_10_2026%2010%2009.pdf) | Retrospectiva del sprint |
| [Retrospectiva 11/11/2026](Fase%202/Evidencias%20Proyecto/Retrospectiva11_11_2026.pdf) | Retrospectiva del sprint |
| [Retrospectiva 29/11/2026](Fase%202/Evidencias%20Proyecto/Retrospectiva%2029_11_2026.pdf) | Retrospectiva del sprint |

**Evidencias grupales e individuales:**

| Documento | Tipo |
| :--- | :--- |
| [Guía Fase 2: Desarrollo Proyecto APT](Fase%202/Evidencias%20Grupales/2.4_GuiaEstudiante_Fase%202_DesarrolloProyecto%20APT.docx) | Grupal |
| [Guía Fase 2: Informe Final Proyecto APT](Fase%202/Evidencias%20Grupales/2.6_GuiaEstudiante_Fase%202_InformeFinalProyecto%20APT.docx) | Grupal |
| [Diarios de reflexión Fase 2](Fase%202/Evidencias%20Individuales/) | Individual |

### Fase 3: Cierre

| Documento | Tipo |
| :--- | :--- |
| [Presentación final del proyecto](Fase%203/Evidencias%20Grupales/Presentaci%C3%B3n%20final%20del%20proyecto.pptx) | Grupal |
| [Diario de reflexión Fase 3: Benjamín Osses](Fase%203/Evidencias%20Individuales/Benjamin_Osses_3.1_APT122_DiarioReflexionFase3.docx) | Individual |
| [Diario de reflexión Fase 3: Nefi Apablaza](Fase%203/Evidencias%20Individuales/Nefi_Apablaza_3.1_APT122_DiarioReflexionFase3.docx) | Individual |
| [Diario de reflexión Fase 3: Ximena Campos](Fase%203/Evidencias%20Individuales/Ximena_Campos_3.1_APT122_DiarioReflexionFase3.docx) | Individual |

### Documentación técnica

- [Backend: puesta en marcha y capacidades](src/backend/readme.md)
- [Manual técnico integral del backend](src/backend/documentacion/manual-tecnico-integral-backend.md)
- [Esquema de base de datos](src/backend/documentacion/esquema-base-datos.md)
- [Guía de integración front/API](src/backend/documentacion/guia-integracion-frontend-api.md)
- [Reporte de pruebas de la API (Postman)](src/backend/documentacion/Postman/reporte_de_pruebas_api_overol.md)
- [Pruebas unitarias, de integración y complementarias](src/backend/documentacion/pruebas-unitarias-integracion-y-otras.md)
- [Guía de Docker](src/backend/documentacion/DOCKER.md)
- [Publicación gratuita (hosting)](src/backend/documentacion/HOSTING.md)
- [Bitácora de Docker y publicación](src/backend/documentacion/BITACORA_DOCKER_Y_HOSTING.md)
- [Front: ejecución, roles y estructura](src/overol-front/README.md)
- [Front: despliegue en un servidor](src/overol-front/DESPLIEGUE.md)
- [Front: pruebas manuales](src/overol-front/tests/PRUEBAS_MANUALES.md)

## ⚙️ Instalación y ejecución

### Requisitos previos

- [Git](https://git-scm.com/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (en Windows debe estar abierto antes de usar `docker`)
- Solo si trabajas sin Docker: Python 3.14 para el backend y Python 3.11 o superior para el front

### Opción 1: con Docker (recomendada)

```powershell
# 1. Clonar el repositorio
git clone https://github.com/Nef-Solutions/NXBe.git
cd NXBe

# 2. Crear el archivo de configuración del backend
Copy-Item src\backend\.env.example src\backend\.env

# 3. Levantar base de datos, backend y front
Set-Location src\overol-front
docker compose up --build

# 4. (Una sola vez, en otra ventana) cargar los usuarios de demostración
docker compose exec backend python manage.py seed_demo
```

Luego abre en el navegador:

| Servicio | URL |
| :--- | :--- |
| Front | <http://localhost:8501> |
| API | <http://localhost:8000/api/> |
| Panel de administración | <http://localhost:8000/admin/> |

La guía completa (solo front, solo backend, comandos frecuentes y problemas comunes) está en [DOCKER.md](src/backend/documentacion/DOCKER.md).

### Opción 2: con el script de Windows

```powershell
cd src\overol-front
powershell -ExecutionPolicy Bypass -File scripts\demo_api.ps1 -DemoListo
```

El script levanta la base en Docker, prepara el backend, carga los datos de demostración y abre el front. Más detalles en el [README del front](src/overol-front/README.md).

### Opción 3: sin Docker para el código

Solo la base de datos queda en Docker. Sigue los pasos del [README del backend](src/backend/readme.md) y del [README del front](src/overol-front/README.md).

### Variables de entorno importantes

| Variable | Para qué sirve |
| :--- | :--- |
| `GEMINI_API_KEY` | Respuestas reales del asistente Overil (sin ella, el resto funciona igual) |
| `PAYMENT_RESULT_URL` | Dirección a la que vuelve Webpay después de pagar (`http://localhost:8501/` en local) |
| `OVEROL_API_URL` | Dirección de la API que usa el front (por defecto `http://127.0.0.1:8000/api/`) |
| `OVEROL_MODO_DEMO` | Con `1`, la pantalla de ingreso muestra las cuentas de demostración |
| `OVEROL_SESSION_SECRET` | Clave para cifrar la sesión guardada en el navegador (obligatoria en un servidor público) |
| `EMAIL_BACKEND`, `BREVO_API_KEY`, `DEFAULT_FROM_EMAIL` | Envío de correos en producción con Brevo (en local los correos se muestran en la consola) |

## 🧪 Usuarios de demostración

Los crea el comando `seed_demo`, que deja a los trabajadores verificados, con horario y tarifa de visita, listos para aparecer en el catálogo, y al cliente demo con suscripción vigente. La contraseña de todos es `OverolDemo123!`.

| Rol | Correo |
| :--- | :--- |
| Administrador | `admin@demo.overol.cl` |
| Cliente | `cliente1@demo.overol.cl`, `cliente2@demo.overol.cl` |
| Trabajador | `profesional1@demo.overol.cl`, `profesional2@demo.overol.cl`, `profesional3@demo.overol.cl` |

## ✅ Pruebas

| Parte | Con Docker | Sin Docker |
| :--- | :--- | :--- |
| Backend | `docker compose exec backend python manage.py test` | `python manage.py test` (desde `src/backend/`) |
| Front | — | `python tests/correr_pruebas.py` (desde `src/overol-front/`) |

Estado al 02/12/2026: backend con 158 pruebas (145 pasan en SQLite; el resto necesita PostgreSQL/PostGIS o datos de migraciones) y front con 21 suites y 603 verificaciones, todas en verde. Las pruebas del backend usan una base de datos temporal y simulan Gemini y Transbank. Hay pruebas **unitarias** (serializadores y modelos) y de **integración** (recorren la API completa), documentadas en [pruebas-unitarias-integracion-y-otras.md](src/backend/documentacion/pruebas-unitarias-integracion-y-otras.md). Las pruebas de la API con Postman están en [`src/backend/documentacion/Postman/`](src/backend/documentacion/Postman/).

## 🔌 API

La API usa JSON y JWT en las rutas protegidas:

```http
Authorization: Bearer <access_token>
```

| Prefijo | Funcionalidad |
| :--- | :--- |
| `/api/auth/` | Registro, inicio de sesión, perfiles, foto de perfil (`me/photo/`), recuperación de contraseña, verificación, cuentas e indicadores del admin (`admin/stats/`) |
| `/api/catalog/` | Catálogo de oficios y búsqueda de trabajadores |
| `/api/professionals/` | Oficios, disponibilidad y fotos de trabajos del trabajador autenticado |
| `/api/requests/` | Solicitudes de visita y sus estados |
| `/api/ratings/` | Calificaciones, reseñas y reportes de reseñas |
| `/api/claims/` | Reclamos de posventa |
| `/api/tickets/` | Soporte con categorías, solicitud opcional, conversación (`messages/`) y cambio de estado |
| `/api/urgent/` | Strikes del apartado urgente y apelaciones |
| `/api/notifications/` | Notificaciones internas |
| `/api/professional-center/` | Centro de Desarrollo Profesional |
| `/api/assistant/` | Asistente Overil |
| `/api/payments/` | Suscripción mensual del cliente ($5.000) con Webpay Plus (sandbox), en `subscription/` |
| `/api/admin/` | Documentos de verificación, moderación de comentarios, strikes, bitácora, contenidos del centro profesional y estadísticas heredadas |

El detalle de cada endpoint está en la [guía de integración front/API](src/backend/documentacion/guia-integracion-frontend-api.md).

## 📌 Alcance actual

**Implementado:** registro y verificación manual de trabajadores, búsqueda por palabra clave, filtros y asistente, perfiles con foto, tarifa de visita, cobertura y disponibilidad, solicitudes de visita con zona del hogar y vencimiento a las 72 horas, apartado urgente con strikes y apelaciones, notificaciones, calificaciones y reportes de reseñas, centro de desarrollo profesional, panel de administración (indicadores con gráficos, verificación, cuentas, moderación de comentarios, reclamos, urgencias, contenidos, trazabilidad y soporte), zona de soporte con conversación, asistente Overil, recuperación de contraseña por correo y suscripción mensual del cliente con Webpay Plus sandbox.

> **Cobros:** Overol solo cobra la suscripción mensual de los clientes ($5.000). El cliente le paga la visita directamente al trabajador; la tarifa del perfil es informativa y Overol no cobra comisión.

**Fuera del alcance actual:**

- Cobros reales y renovación automática de la suscripción.
- Mapas en el front.

## 🔒 Seguridad y privacidad

- El **RUT** del usuario nunca se muestra a otros usuarios, en cumplimiento de la ley de protección de datos personales.
- Los visitantes ven solo información profesional, sin datos personales ni de contacto.
- Los documentos de verificación se guardan **cifrados** en almacenamiento privado.
- La sesión que se guarda en el navegador va cifrada.
- **No subas** el archivo `src/backend/.env` ni las carpetas `media/` y `private_media/` al repositorio (ya están en `.gitignore`).
- Antes de publicar, cambia `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, CORS y las credenciales de la base de datos.

## 👩‍💻 Equipo

| Integrante | Rol |
| :--- | :--- |
| Ximena Andrea Campos García | Product Owner |
| Nefi Andrés Apablaza Olivares | Desarrollador Back-end |
| Benjamín Cristóbal Osses Venegas | Desarrollador Front-end |

---

<p align="center">
  Hecho con 🧡 por el equipo <strong>NXBe</strong> · Capstone APT122 · DUOC UC · 2026
</p>
