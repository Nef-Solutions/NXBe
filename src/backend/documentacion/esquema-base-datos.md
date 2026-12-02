# Esquema de base de datos de Overol

**Actualizado:** 2 de diciembre de 2026 (última migración: `visits.0009_supportticket_category`).

Diagrama entidad-relación generado a partir de los modelos Django actuales (se
obtuvo recorriendo `apps.get_models()`, no a mano). Representa las entidades de
negocio de las apps `authentication`, `catalog`, `visits`, `assistant` y
`payments`; omite tablas internas del framework (permisos, grupos, sesiones,
blacklist JWT) y las tablas Many-to-Many automáticas.

- **Producción:** PostgreSQL en Supabase (con PostGIS habilitado por `catalog.0003`).
- **Local:** PostgreSQL en Docker (`docker-compose.yml`) o en la máquina; las pruebas
  pueden correr en SQLite (`DATABASE_ENGINE=sqlite3`). Ver [DOCKER.md](DOCKER.md).
- **Cómo se aplica:** el contenedor del backend ejecuta `python manage.py migrate --noinput`
  al arrancar, así que cada despliegue en Render aplica sola cualquier migración nueva.

```mermaid
erDiagram
    USER {
        bigint id PK
        string email UK
        string username UK
        string rut UK "nullable"
        string role "CLIENT | PROFESSIONAL | ADMIN"
        string account_status "ACTIVE | SUSPENDED | BLOCKED | DEACTIVATED"
        string first_name "se guarda con mayúscula inicial"
        string last_name "se guarda con mayúscula inicial"
        string phone
        string address
        string commune
        file profile_photo
        string contact_preference
        datetime subscription_expires_at "suscripción del cliente"
        smallint failed_login_attempts
        datetime locked_until
        datetime privacy_policy_accepted_at
        string privacy_policy_version
        datetime date_joined
    }

    PROFESSIONAL_PROFILE {
        bigint id PK
        bigint user_id FK,UK
        string rut UK
        file id_card_front "privado"
        file id_card_back "privado"
        string verification_status "PENDING | APPROVED | REJECTED"
        decimal visit_fee
        datetime subscription_expires_at "histórico, sin uso"
        boolean accepts_urgent
        datetime urgent_suspended_until
        decimal rating_avg
        string headline
        string bio
        string contact_preference
        file certifications
        json work_days
        time work_start
        time work_end
        boolean is_available
        json coverage_communes
        decimal service_latitude
        decimal service_longitude
    }

    PROFESSIONAL_WORK_PHOTO {
        bigint id PK
        bigint professional_id FK
        file image
        datetime created_at
    }

    PASSWORD_RESET_CODE {
        bigint id PK
        bigint user_id FK
        string code_hash
        datetime expires_at
        smallint attempts
        datetime consumed_at
        datetime created_at
    }

    VERIFICATION_CASE_MESSAGE {
        bigint id PK
        bigint professional_id FK
        text message
        text admin_response
        datetime admin_read_at
        datetime resolved_at
        datetime created_at
    }

    VERIFICATION_THREAD_MESSAGE {
        bigint id PK
        bigint professional_id FK
        bigint sender_id FK
        text body
        datetime read_at
        datetime created_at
    }

    HOME_ZONE {
        bigint id PK
        string name UK
        text description
    }

    TRADE_CATEGORY {
        bigint id PK
        string name UK
        text keywords
        boolean is_active
    }

    SPECIALTY {
        bigint id PK
        bigint category_id FK
        string name
    }

    PROFESSIONAL_TRADE {
        bigint id PK
        bigint professional_id FK
        bigint category_id FK
        smallint years_experience
        text description
        file certification
        boolean certification_verified
        boolean is_active
    }

    VISIT_REQUEST {
        bigint id PK
        bigint client_id FK
        bigint professional_id FK
        bigint specialty_id FK "nullable"
        bigint trade_id FK "nullable"
        bigint home_zone_id FK "nullable"
        string status "PENDING ... FORCED_CLOSED"
        boolean is_urgent
        text problem_description
        string tentative_schedule
        date visit_date
        string visit_time
        string commune
        string visit_address
        text rejection_reason
        string cancelled_by
        string cancel_reason
        datetime expires_at "72 h, o 3 h si es urgente"
        datetime professional_confirmed_at
        datetime client_confirmed_at
        datetime completed_at
        datetime created_at
        datetime updated_at
    }

    RATING {
        bigint id PK
        bigint visit_id FK
        bigint author_id FK
        bigint target_id FK
        bigint trade_id FK "nullable"
        smallint quality "1 a 5"
        smallint punctuality "1 a 5"
        smallint treatment "1 a 5"
        text comment "obligatorio en la API"
        boolean is_visible
        boolean is_reported
        string report_reason
        datetime created_at
    }

    AFTER_SALES_CLAIM {
        bigint id PK
        bigint visit_id FK,UK
        bigint client_id FK
        text description
        text professional_response
        text admin_message
        text admin_resolution
        string status "OPEN ... RESOLVED"
        datetime created_at
        datetime resolved_at
    }

    SUPPORT_TICKET {
        bigint id PK
        bigint user_id FK
        string category "GENERAL | REQUEST | NEW_TRADE | ACCOUNT | APPEAL"
        bigint visit_id FK "nullable"
        string subject
        text description
        text response
        string status "OPEN | IN_REVIEW | RESOLVED"
        datetime created_at
        datetime updated_at
    }

    SUPPORT_TICKET_MESSAGE {
        bigint id PK
        bigint ticket_id FK
        bigint sender_id FK
        text body
        datetime created_at
    }

    NOTIFICATION {
        bigint id PK
        bigint recipient_id FK
        bigint related_visit_id FK "nullable"
        string title
        text message
        boolean is_read
        datetime created_at
    }

    URGENT_STRIKE {
        bigint id PK
        bigint professional_id FK
        bigint visit_id FK "nullable"
        string reason
        string status "ACTIVE | SERVED | REVOKED"
        bigint created_by_id FK "nullable: automático"
        datetime suspension_until
        string appeal_status "vacío | PENDING | ACCEPTED | REJECTED"
        bigint appeal_ticket_id FK,UK "nullable"
        bigint revoked_by_id FK "nullable"
        string revoke_reason
        datetime revoked_at
        datetime created_at
    }

    PROFESSIONAL_CONTENT {
        bigint id PK
        string title
        text description
        string module "TAX | SAFETY | MANAGEMENT"
        string url
        boolean is_external
        boolean is_visible
        int order
    }

    CONTENT_PROGRESS {
        bigint id PK
        bigint professional_id FK
        bigint content_id FK
        datetime completed_at
    }

    ADMIN_AUDIT_LOG {
        bigint id PK
        bigint administrator_id FK
        string action
        text reason
        string target_type
        bigint target_id
        datetime created_at
    }

    ASSISTANT_DAILY_USAGE {
        bigint id PK
        bigint user_id FK "null = contador global"
        date date
        smallint request_count
    }

    PROFESSIONAL_SUBSCRIPTION_PLAN {
        bigint id PK
        string code UK
        string name
        decimal amount
        smallint duration_months
        boolean is_active "máximo uno activo"
        datetime created_at
        datetime updated_at
    }

    PAYMENT_TRANSACTION {
        bigint id PK
        bigint payer_id FK
        bigint visit_id FK "nullable"
        bigint professional_id FK "nullable, pagos antiguos"
        bigint subscriber_id FK "nullable, suscripción del cliente"
        bigint subscription_plan_id FK "nullable"
        smallint subscription_duration_months
        decimal amount
        string buy_order UK
        string session_id
        string token_hash
        string status "PENDING | AUTHORIZED | REJECTED | FAILED"
        int response_code
        datetime created_at
        datetime updated_at
    }

    USER ||--o| PROFESSIONAL_PROFILE : "tiene"
    PROFESSIONAL_PROFILE ||--o{ PROFESSIONAL_WORK_PHOTO : "publica"
    USER ||--o{ PASSWORD_RESET_CODE : "solicita"
    PROFESSIONAL_PROFILE ||--o{ VERIFICATION_CASE_MESSAGE : "tiene"
    PROFESSIONAL_PROFILE ||--o{ VERIFICATION_THREAD_MESSAGE : "tiene"
    USER ||--o{ VERIFICATION_THREAD_MESSAGE : "envía"

    HOME_ZONE }o--o{ TRADE_CATEGORY : "se asocia a"
    TRADE_CATEGORY ||--o{ SPECIALTY : "agrupa"
    PROFESSIONAL_PROFILE }o--o{ SPECIALTY : "está calificado en"
    PROFESSIONAL_PROFILE ||--o{ PROFESSIONAL_TRADE : "declara"
    TRADE_CATEGORY ||--o{ PROFESSIONAL_TRADE : "corresponde a"

    USER ||--o{ VISIT_REQUEST : "cliente"
    PROFESSIONAL_PROFILE ||--o{ VISIT_REQUEST : "atiende"
    SPECIALTY o|--o{ VISIT_REQUEST : "especialidad opcional"
    PROFESSIONAL_TRADE o|--o{ VISIT_REQUEST : "oficio opcional"
    HOME_ZONE o|--o{ VISIT_REQUEST : "zona opcional"

    VISIT_REQUEST ||--o{ RATING : "recibe"
    USER ||--o{ RATING : "autor"
    USER ||--o{ RATING : "evaluado"
    PROFESSIONAL_TRADE o|--o{ RATING : "oficio opcional"

    VISIT_REQUEST ||--o| AFTER_SALES_CLAIM : "puede tener"
    USER ||--o{ AFTER_SALES_CLAIM : "cliente"
    USER ||--o{ SUPPORT_TICKET : "crea"
    VISIT_REQUEST o|--o{ SUPPORT_TICKET : "solicitud opcional"
    SUPPORT_TICKET ||--o{ SUPPORT_TICKET_MESSAGE : "contiene"
    USER ||--o{ SUPPORT_TICKET_MESSAGE : "envía"

    PROFESSIONAL_PROFILE ||--o{ URGENT_STRIKE : "recibe"
    VISIT_REQUEST o|--o| URGENT_STRIKE : "origina"
    SUPPORT_TICKET o|--o| URGENT_STRIKE : "apelación"
    USER o|--o{ URGENT_STRIKE : "creó o anuló"

    USER ||--o{ NOTIFICATION : "recibe"
    VISIT_REQUEST o|--o{ NOTIFICATION : "relacionada opcional"
    PROFESSIONAL_PROFILE ||--o{ CONTENT_PROGRESS : "registra"
    PROFESSIONAL_CONTENT ||--o{ CONTENT_PROGRESS : "tiene avances"
    USER ||--o{ ADMIN_AUDIT_LOG : "administrador"
    USER o|--o{ ASSISTANT_DAILY_USAGE : "cuota; null es global"

    USER ||--o{ PAYMENT_TRANSACTION : "paga"
    USER o|--o{ PAYMENT_TRANSACTION : "suscriptor"
    VISIT_REQUEST o|--o{ PAYMENT_TRANSACTION : "pago de visita"
    PROFESSIONAL_PROFILE o|--o{ PAYMENT_TRANSACTION : "pago antiguo de suscripción"
    PROFESSIONAL_SUBSCRIPTION_PLAN o|--o{ PAYMENT_TRANSACTION : "plan comprado"
```

## Valores de los campos con opciones

| Tabla.campo | Valores (código → texto) |
|---|---|
| `User.role` | `CLIENT` Cliente · `PROFESSIONAL` Profesional · `ADMIN` Administrador |
| `User.account_status` | `ACTIVE` Activa · `SUSPENDED` Suspendida · `BLOCKED` Bloqueada · `DEACTIVATED` Dada de baja |
| `ProfessionalProfile.verification_status` | `PENDING` Pendiente · `APPROVED` Aprobado · `REJECTED` Rechazado |
| `VisitRequest.status` | `PENDING` Pendiente · `ACCEPTED` Aceptada · `REJECTED` Rechazada · `CANCELLED` Cancelada · `EXPIRED` Vencida · `PROFESSIONAL_FINISHED` Finalizada por profesional · `COMPLETED` Completada · `FORCED_CLOSED` Cerrada por administración |
| `AfterSalesClaim.status` | `OPEN` Abierto · `PROFESSIONAL_RESPONDED` Respondido por profesional · `ESCALATED` Escalado · `MEDIATED` Mediación · `RESOLVED` Resuelto |
| `SupportTicket.status` | `OPEN` Abierto · `IN_REVIEW` En revisión · `RESOLVED` Resuelto |
| `SupportTicket.category` | `GENERAL` Consulta general · `REQUEST` Problema con una solicitud · `NEW_TRADE` Agregar un oficio · `ACCOUNT` Cuenta o suscripción · `APPEAL` Apelación de strike |
| `UrgentStrike.status` | `ACTIVE` vigente · `SERVED` cumplido con suspensión · `REVOKED` anulado |
| `UrgentStrike.appeal_status` | vacío (sin apelación) · `PENDING` · `ACCEPTED` · `REJECTED` |
| `ProfessionalContent.module` | `TAX` Tributario · `SAFETY` Seguridad · `MANAGEMENT` Gestión |
| `PaymentTransaction.status` | `PENDING` · `AUTHORIZED` · `REJECTED` · `FAILED` |

## Restricciones de base de datos

| Tabla | Restricción | Qué garantiza |
|---|---|---|
| `ProfessionalTrade` | `unique_active_trade_category` | Un profesional no repite un oficio activo |
| `Rating` | `unique_rating_per_author_visit` | Cada persona califica una sola vez cada solicitud |
| `ContentProgress` | `unique_content_progress` | Un avance por contenido y profesional |
| `UrgentStrike` | `one_urgent_strike_per_visit` | Una solicitud urgente genera como máximo un strike |
| `AssistantDailyUsage` | `assistant_user_daily_unique`, `assistant_global_daily_unique` | Un contador por usuario y día, y uno global por día |
| `ProfessionalSubscriptionPlan` | `only_one_active_subscription_plan`, `subscription_plan_amount_positive`, `subscription_plan_duration_positive` | Un solo plan activo, monto y duración positivos |
| `PaymentTransaction` | `payment_has_exactly_one_target` | Cada pago apunta a una sola cosa: visita, profesional (antiguo) o suscriptor |
| `PaymentTransaction` | `subscription_plan_only_for_subscription_payment` | El plan solo se usa en pagos de suscripción |

## Migraciones

Todas viven en `apps/<app>/migrations/`. Las de datos (marcadas con **datos**) modifican registros existentes.

| App | Migración | Qué hace |
|---|---|---|
| authentication | `0001` – `0011` | Usuario personalizado, perfil profesional, verificación con cédula, seguridad de la cuenta, mensajes de verificación, foto y preferencias de contacto, fotos de trabajos, ubicación del servicio |
| authentication | `0012_professionalprofile_visit_fee_validators` | Validadores de la tarifa de visita |
| authentication | `0013_professionalprofile_accepts_urgent_and_more` | `User.subscription_expires_at`, `accepts_urgent` y `urgent_suspended_until` del profesional |
| authentication | `0014_capitalize_person_names` | **Datos:** nombres y apellidos existentes con mayúscula inicial |
| catalog | `0001` – `0002` | Zonas, oficios, especialidades y oficios del profesional |
| catalog | `0003_enable_postgis` | Habilita la extensión PostGIS (en SQLite no hace nada) |
| catalog | `0004`, `0005` | **Datos:** catálogo inicial y catálogo oficial de oficios |
| catalog | `0006_tradecategory_is_active` | Oficios activos o retirados |
| catalog | `0007_seed_home_zones_and_deactivate_removed_trades` | **Datos:** zonas del hogar y oficios retirados |
| visits | `0001` – `0003` | Solicitudes, calificaciones, reclamos, tickets, notificaciones, centro profesional, bitácora |
| visits | `0004_seed_safety_resources` | **Datos:** contenidos de seguridad del centro profesional |
| visits | `0005`, `0007` | **Datos:** vencimientos de solicitudes (72 horas) y oficio de solicitudes antiguas |
| visits | `0006` | Mensaje del admin en reclamos, oficio de la solicitud y otros |
| visits | `0008_visitrequest_is_urgent_urgentstrike` | `VisitRequest.is_urgent` y tabla `UrgentStrike` |
| visits | `0009_supportticket_category` | `SupportTicket.category` y **datos:** clasifica tickets existentes (apelaciones → `APPEAL`, con solicitud → `REQUEST`) |
| assistant | `0001_initial` | Cuota diaria del asistente |
| payments | `0001` – `0002` | Transacciones de pago con Transbank |
| payments | `0003_professionalsubscriptionplan_and_payment_plan` | Planes de suscripción (**datos:** plan `professional-monthly` de $10.000) |
| payments | `0004_expire_old_pending_payments` | **Datos:** vence pagos pendientes antiguos |
| payments | `0005` | `PaymentTransaction.subscriber` y nueva regla de destino único |
| payments | `0006_client_subscription_plan_5000` | **Datos:** desactiva `professional-monthly` y crea `client-monthly` ($5.000, 1 mes) |

## Reglas y notas de lectura

- **Suscripción:** la paga el cliente. La vigencia está en `User.subscription_expires_at`;
  `ProfessionalProfile.subscription_expires_at` se conserva como histórico y ya no se usa.
  No hay tabla de períodos: cada pago autorizado extiende la fecha.
- `PROFESSIONAL_SUBSCRIPTION_PLAN` tiene como máximo un plan activo. Hoy es `client-monthly`
  ($5.000 CLP, un mes). El monto y la duración se cambian desde Django Admin.
- `PAYMENT_TRANSACTION.amount` y `subscription_duration_months` se guardan al iniciar el pago:
  cambiar el plan no altera pagos ya iniciados.
- **Nombres:** `first_name` y `last_name` se normalizan al guardar (`sanitize_person_name`):
  mayúscula inicial por palabra, partículas en minúscula («de», «del», «la», «las», «los», «y», «e») salvo al
  inicio, y mayúscula tras un apóstrofe de una letra («O'Higgins»).
- **Solicitudes:** la API exige oficio (`trade`) o especialidad (`specialty`), aunque ambas
  columnas aceptan nulo. Una solicitud normal vence a las 72 horas; una urgente, a las 3 horas.
- **Tickets:** la descripción también se guarda como primer `SUPPORT_TICKET_MESSAGE` desde
  `visits.0009` (los tickets anteriores no la tienen en el hilo). Un ticket `REQUEST` exige
  `visit_id`; `APPEAL` solo lo crea la apelación de un strike.
- **Calificaciones:** `is_visible=false` oculta el comentario del perfil y lo saca del
  promedio `rating_avg` del profesional; ocultar o mostrar queda en `ADMIN_AUDIT_LOG`.
- `ADMIN_AUDIT_LOG.target_type` y `target_id` describen el objeto afectado (`User`, `Rating`,
  `SupportTicket`, `UrgentStrike`, `ProfessionalContent`…), pero no son clave foránea.
- Los archivos (cédulas, fotos, certificaciones) están en almacenamiento: en producción, buckets
  S3 de Supabase (uno público y uno privado para cédulas); en local, `media/` y `private_media/`.
  La base guarda solo la ruta. Las cédulas se cifran con `PRIVATE_MEDIA_ENCRYPTION_KEY`.
- Las tablas Many-to-Many automáticas (`HOME_ZONE`–`TRADE_CATEGORY`, `SPECIALTY`–`PROFESSIONAL_PROFILE`)
  no se dibujan como entidades.

## Fuente

- [Modelos de autenticación](../apps/authentication/models.py)
- [Modelos de catálogo](../apps/catalog/models.py)
- [Modelos de visitas, soporte, strikes y contenido](../apps/visits/models.py)
- [Modelo de cuotas Overil](../apps/assistant/models.py)
- [Modelos de pagos](../apps/payments/models.py)
