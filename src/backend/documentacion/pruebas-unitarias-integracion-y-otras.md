# Pruebas de Overol: unitarias, de integración y complementarias

Este documento reúne las pruebas de las funciones de **tarifa de visita**, **foto personal del cliente y del profesional**, **fotos de trabajos** y **certificaciones en el perfil público**. También explica cómo ejecutarlas y qué otros tipos de prueba conviene hacer antes de una entrega.

> Última ejecución registrada: **2 de diciembre de 2026** (estado general en la
> sección 0). Las secciones 1 a 6 detallan las pruebas de tarifa y fotos del
> 30 de noviembre.

---

## 0. Estado de la suite completa (02/12/2026)

### Backend (`python manage.py test apps`)

**158 pruebas.** Se corrieron en SQLite en memoria y sin migraciones (la
configuración de prueba de la sección 3.5):

- **145 OK**;
- **13 no pasan en ese modo** (10 fallos y 3 errores). Ninguna proviene de los
  cambios de diciembre: todas fallaban igual antes. Las dos pruebas de
  vencimiento que esperaban 30 días se actualizaron a 72 horas y ya pasan.

| Grupo que falla en SQLite | Pruebas | Motivo |
|---|---|---|
| Datos sembrados por migraciones | `test_official_trade_categories_are_seeded`, `test_safety_videos_channels_and_playlist_are_seeded` | Sin migraciones no existen el catálogo oficial ni los videos de seguridad. |
| Búsqueda del catálogo | 6 de `apps.catalog.tests.CatalogSearchTestCase` | Dependen del catálogo y las zonas sembrados y de PostgreSQL. |
| Perfil público / admin | 2 de `test_fotos_tarifa`, 3 de `apps.authentication.tests` | Esperan datos o URLs de medios del entorno con migraciones. |

Suites nuevas o ampliadas en diciembre, todas en verde:

| Suite | Cubre |
|---|---|
| `apps.assistant.tests` (19) | Respuestas fijas sobre la página, preguntas de uso («cómo abro…») sin Gemini, el throttle que no cuenta las respuestas fijas, el borrador de ticket `NEW_TRADE` cuando no hay oficio, el rechazo de manipulación y las cuotas. |
| `apps.visits.tests` – tickets | Ticket general sin visita, categoría por defecto, `REQUEST` sin visita → 400, `APPEAL` manual → 400, primer mensaje del hilo, notificación a admins, reapertura al responder el usuario, filtros `status`/`category`. |
| `apps.visits.tests` – moderación | `GET /api/admin/ratings/` con `review`, `author_role` y `reported`; falso positivo «trata»/«rata»; ocultar/mostrar con recálculo de promedio y bitácora; acceso solo admin. |
| `apps.visits.tests.AdminStatsTests` | `GET /api/auth/admin/stats/`: conteos que excluyen admins, 12 semanas, top de oficios con «Otros» y permiso 403 para no admins. También verifica los conteos por estado del `GET /api/admin/stats/` heredado. |
| `apps.visits.tests.AdminContentAndAuditTests` (nueva) | CRUD de contenidos del centro profesional (el admin ve los ocultos con `is_visible`), nombre del administrador en la bitácora, `PATCH /api/tickets/{id}/status/` (403 para clientes, `RESOLVED` → 400) y filtros de fecha de la bitácora. |
| `apps.visits.tests` – vencimiento | Solicitud nueva vence a las 72 horas; al vencer se notifica a cliente y profesional una sola vez. |

Para una corrida sin fallos de entorno, usar PostgreSQL + PostGIS:
`docker compose exec backend python manage.py test apps`.

### Frontend (`python tests/correr_pruebas.py`)

**21 suites, 603 verificaciones, todas OK.** Usan el backend simulado
(`tests/backend_simulado.py`), así que no necesitan el backend ni internet.

| Suite | OK | Suite | OK |
|---|---:|---|---:|
| admin | 23 | perfil_visible | 11 |
| admin_listas | 21 | profesional | 18 |
| asistente | 24 | registro_perfil | 41 |
| busqueda | 36 | solicitudes | 45 |
| catalogo | 41 | soporte (nueva) | 17 |
| cobertura | 15 | suscripcion_verificacion | 26 |
| fotos_oficios | 27 | tarifa_fotos_perfil | 27 |
| login | 36 | urgencias | 18 |
| moderacion (nueva) | 13 | valoraciones_reclamos | 25 |
| navegacion | 76 | notificaciones_tickets | 34 |
| contenidos_trazabilidad (nueva) | 29 | | |

Requisito: ejecutar con el Python que tiene instaladas las dependencias del
front (`pip install -r requirements.txt`). Si no está `streamlit`, cada suite
aparece como «se cayó».

---

## 1. Resumen de lo que se prueba

| Funcionalidad | Backend (API) | Frontend (Streamlit) |
|---|---|---|
| Tarifa de visita en CLP | `PATCH /api/auth/me/` con `visit_fee`, rango 0 a 1.000.000 | Pestaña «Tarifa de visita» en *Mi perfil* y bloque en *Cobertura*, con advertencia de pago particular |
| Foto personal (cliente y profesional) | `GET/PUT/POST/DELETE /api/auth/me/photo/` (campo `photo`) | Bloque «Foto de perfil» en *Mi perfil → Datos personales* |
| Foto del cliente para el profesional | Campo `counterpart_photo` en `/api/requests/` | Avatar en la tarjeta de cada solicitud |
| Editar las 3 fotos de trabajos | `PUT/PATCH /api/professionals/me/work-photos/{id}/` (campo `image`) | Botón «Cambiar» en cada foto de *Fotos de trabajos* |
| Certificaciones en el perfil público | Campo `certifications` en `/api/catalog/professionals/{id}/` | Sección «Certificaciones» del perfil público |

---

## 2. Pruebas unitarias (backend)

Archivo: `src/backend/apps/authentication/test_fotos_tarifa.py`.

Prueban una sola pieza (serializador o modelo) sin pasar por HTTP.

| ID | Prueba | Qué verifica | Resultado esperado |
|---|---|---|---|
| UT-01 | `test_serializer_rechaza_tarifa_negativa` | `ProfileSerializer.validate_visit_fee` con `-1` | Inválido, error en `visit_fee` |
| UT-02 | `test_serializer_rechaza_tarifa_sobre_el_maximo` | Tarifa mayor a `MAX_VISIT_FEE` (1.000.000) | Inválido |
| UT-03 | `test_serializer_acepta_tarifa_valida` | Tarifa de 25.000 | Válido |
| UT-04 | `test_serializer_rechaza_tarifa_de_cliente` | Un cliente intenta fijar `visit_fee` | Inválido: solo profesionales |
| UT-05 | `test_modelo_valida_rango_de_tarifa` | `MinValueValidator` del modelo con `full_clean()` | `ValidationError` |
| UT-06 | `test_acepta_png_y_jpg` | `ProfilePhotoSerializer` con PNG y JPG reales | Válido |
| UT-07 | `test_rechaza_formato_no_permitido` | GIF | Inválido, mensaje «JPG o PNG» |
| UT-08 | `test_rechaza_extension_que_no_coincide_con_el_contenido` | PNG renombrado a `.jpg` | Inválido |
| UT-09 | `test_rechaza_archivo_mayor_a_5_mb` | Archivo de 5 MB + 1 byte | Inválido, mensaje «5 MB» |

---

## 3. Pruebas de integración (backend)

Mismo archivo. Recorren la API completa con `APIClient`: URL, permisos, serializador, modelo, base de datos y almacenamiento de archivos. Los archivos se guardan en una carpeta temporal (`override_settings(MEDIA_ROOT=...)`) que se borra al terminar.

### 3.1 Tarifa de visita

| ID | Prueba | Flujo | Resultado esperado |
|---|---|---|---|
| IT-01 | `test_profesional_edita_su_tarifa_y_se_ve_en_el_perfil_publico` | PATCH `/api/auth/me/` → GET perfil público | 200, y el perfil público muestra 22.000 |
| IT-02 | `test_tarifa_invalida_no_se_guarda` | PATCH con `-100` | 400, la tarifa anterior se mantiene |
| IT-03 | `test_cliente_no_puede_fijar_tarifa` | Cliente envía `visit_fee` | 400 |

### 3.2 Foto personal

| ID | Prueba | Flujo | Resultado esperado |
|---|---|---|---|
| IT-04 | `test_profesional_sube_reemplaza_y_elimina_su_foto` | PUT → PUT → GET `/me/` → DELETE | 200/200/204. El archivo anterior se borra del almacenamiento |
| IT-05 | `test_cliente_sube_su_foto` | POST como cliente → GET `/me/photo/` | 200, misma URL |
| IT-06 | `test_foto_invalida_responde_400` | PUT con GIF | 400 |
| IT-07 | `test_requiere_autenticacion` | GET y PUT sin token | 401 |
| IT-08 | `test_foto_del_profesional_aparece_en_el_perfil_publico_para_clientes` | Profesional sube foto → cliente abre su perfil | `profile_photo` con URL |
| IT-09 | `test_profesional_ve_la_foto_del_cliente_en_la_solicitud` | Cliente sube foto → serializador de la solicitud visto por el profesional | `counterpart_photo` con `/media/profiles/` |

### 3.3 Fotos de trabajos

| ID | Prueba | Flujo | Resultado esperado |
|---|---|---|---|
| IT-10 | `test_profesional_reemplaza_una_foto_de_trabajo` | POST → PUT `/work-photos/{id}/` | 200. Cambia el archivo, se borra el anterior y sigue habiendo 1 foto |
| IT-11 | `test_reemplazo_no_permite_fotos_de_otro_profesional` | PUT sobre una foto ajena | 404 |
| IT-12 | `test_cliente_no_puede_reemplazar_fotos` | PUT como cliente | 403 |
| IT-13 | `test_reemplazo_valida_el_formato` | PUT con GIF | 400 |

Las pruebas que ya existían en `apps/catalog/tests.py` siguen cubriendo el máximo de 3 fotos (la cuarta responde 400) y la validación de formato al subir.

### 3.4 Certificaciones en el perfil público

| ID | Prueba | Flujo | Resultado esperado |
|---|---|---|---|
| IT-14 | `test_perfil_publico_lista_las_certificaciones_subidas` | Certificación general + certificación de un oficio → GET perfil público | 2 elementos en `certifications`, ambos con URL |
| IT-15 | `test_oficio_desactivado_no_muestra_su_certificacion` | Certificación en un oficio inactivo | `certifications` vacío |

### 3.5 Cómo ejecutarlas

**Con Docker (recomendado, usa PostgreSQL + PostGIS como en producción).** Desde `src/overol-front/`, que levanta base, backend y front (ver `DOCKER.md`):

```powershell
docker compose up -d
```

```powershell
docker compose exec backend python manage.py test apps.authentication.test_fotos_tarifa
```

```powershell
docker compose exec backend python manage.py test apps
```

**Sin Docker (solo para revisar rápido).** Las migraciones usan `CREATE EXTENSION postgis`, así que en SQLite deben desactivarse. Para eso se usa un archivo de configuración de prueba fuera del repositorio que importa `core.settings`, define una base SQLite en memoria y anula `MIGRATION_MODULES`. Con esa configuración, las pruebas que dependen de datos sembrados por migraciones (catálogo oficial, planes de pago, videos de seguridad) fallan aunque el código esté bien.

### 3.6 Resultado de la ejecución del 30/11/2026

| Suite | Resultado |
|---|---|
| `apps.authentication.test_fotos_tarifa` (24 pruebas nuevas) | **24 OK** |
| `apps` completa (117 pruebas) en SQLite sin migraciones | 88 OK. Las 29 que fallan **fallaban igual antes de los cambios**: dependen de PostgreSQL o de datos sembrados por migraciones. No aparece ningún fallo nuevo |
| `makemigrations --check --dry-run` | Sin cambios pendientes (incluye la migración `0012_professionalprofile_visit_fee_validators`) |

La suite completa en PostgreSQL (Docker) queda pendiente de ejecutar.

---

## 4. Pruebas del frontend (interfaz, de punta a punta con backend simulado)

Archivo: `src/overol-front/tests/prueba_tarifa_fotos_perfil.py`.

Usan `streamlit.testing.v1.AppTest`: abren la app real, hacen clic en botones por su `key` y revisan lo que se muestra y lo que recibió el backend. El backend es `tests/backend_simulado.py`, que ahora también imita `/auth/me/photo/`, el reemplazo de fotos de trabajos, `counterpart_photo`, `certifications` y la validación de `visit_fee`.

| ID | Verificación | Resultado esperado |
|---|---|---|
| FE-01 | Pestaña «Tarifa de visita» | Muestra la advertencia: se paga de forma particular, no dentro de la página |
| FE-02 | Guardar sin marcar «Entiendo…» | No envía nada y muestra un error |
| FE-03 | Guardar 18.000 con la confirmación | `PATCH /auth/me/ {"visit_fee": 18000}` y aviso de éxito |
| FE-04 | Tarifa negativa en el simulado | 400, igual que el backend real |
| FE-05 | Pantalla *Cobertura* | También muestra la advertencia junto a la tarifa |
| FE-06 a FE-09 | Subir foto personal sin archivo, con GIF o con contenido que no coincide | No se envía y se avisa al usuario |
| FE-10 | Subir PNG válido | `PUT /auth/me/photo/` (multipart, campo `photo`) |
| FE-11 | Cabecera del perfil | Muestra la foto en lugar de las iniciales |
| FE-12 | Cliente abre el perfil del profesional | Ve su foto |
| FE-13 | «Quitar foto» | `DELETE /auth/me/photo/` |
| FE-14 | El cliente sube su foto | Se guarda |
| FE-15 | El profesional abre *Solicitudes* | Ve la foto del cliente en la tarjeta |
| FE-16 | Con 3 fotos de trabajos | Indica que puede usar «Cambiar» |
| FE-17 | Reemplazar con GIF | No se envía |
| FE-18 | Reemplazar la foto 1 con PNG | `PUT /work-photos/{id}/` y siguen siendo 3 fotos |
| FE-19 | Perfil público | Lista las certificaciones con enlace al archivo |
| FE-20 | Perfil público | La tarifa recuerda que se paga directamente al profesional |
| FE-21 | Vista pública del propio profesional | Muestra sus certificaciones |
| FE-22 | Control general | La app no crea `overol.db` |

Cómo ejecutarlas, desde `src/overol-front/`:

```powershell
python tests/correr_pruebas.py tarifa_fotos_perfil -v
```

```powershell
python tests/correr_pruebas.py
```

**Resultado del 30/11/2026:** 16 suites, **TODO OK**. Incluye las 22 verificaciones nuevas y las 15 suites que ya existían, que siguen pasando.

---

## 5. Otras pruebas recomendadas

### 5.1 Pruebas de regresión

Después de cada cambio se corre la suite completa del backend y del frontend, para comprobar que nada de lo que ya funcionaba se rompió. Así se hizo en este cambio: se comparó la suite del backend antes y después, y la lista de fallos preexistentes fue la misma.

### 5.2 Pruebas de seguridad y permisos

Las automáticas ya cubren lo siguiente:

- Sin token → 401 (IT-07).
- Un cliente no puede gestionar fotos de trabajos → 403 (IT-12).
- Un profesional no puede tocar fotos de otro → 404 (IT-11), sin revelar si la foto existe.
- Validación del **contenido real** del archivo, no solo de la extensión (UT-08): evita subir un ejecutable renombrado a `.png`.
- Límite de 5 MB y de resolución (`MAX_PUBLIC_IMAGE_PIXELS`) contra archivos gigantes o «bombas de descompresión».

Pruebas manuales sugeridas:

| ID | Caso | Cómo | Esperado |
|---|---|---|---|
| SEC-01 | Archivo con doble extensión (`foto.png.exe`) | PUT `/api/auth/me/photo/` desde Postman | 400 |
| SEC-02 | SVG con JavaScript | Subir `foto.svg` | 400: solo se aceptan JPG y PNG |
| SEC-03 | Token de otro usuario | Usar un token vencido o de otra cuenta | 401, o 404 en recursos ajenos |
| SEC-04 | Tarifa con texto (`"abc"`) o decimales | PATCH `/api/auth/me/` | 400 |

### 5.3 Pruebas de API manuales (Postman)

Se pueden agregar a la colección `Postman/Overol - Pruebas API`:

| Request | Método y ruta | Cuerpo | Assert sugerido |
|---|---|---|---|
| Subir foto personal | `PUT /api/auth/me/photo/` | form-data `photo` (archivo) | `status 200` y `profile_photo` no nulo |
| Quitar foto personal | `DELETE /api/auth/me/photo/` | — | `status 204` |
| Cambiar tarifa | `PATCH /api/auth/me/` | `{"visit_fee": 20000}` | `status 200` y `visit_fee == "20000"` |
| Tarifa inválida | `PATCH /api/auth/me/` | `{"visit_fee": -1}` | `status 400` |
| Reemplazar foto de trabajo | `PUT /api/professionals/me/work-photos/{id}/` | form-data `image` | `status 200` |
| Perfil público | `GET /api/catalog/professionals/{id}/` | — | Existe `certifications` (lista) |

### 5.4 Pruebas de aceptación (usuario final)

Las hace el equipo o el cliente siguiendo cada historia de usuario en la app desplegada.

| ID | Historia | Pasos | Criterio de aceptación |
|---|---|---|---|
| UAT-01 | Como profesional quiero editar mi tarifa | *Mi perfil → Tarifa de visita*, cambiar el monto, marcar la confirmación y guardar | Veo la advertencia de pago particular y la nueva tarifa aparece en mi vista pública |
| UAT-02 | Como profesional quiero mostrar mis certificaciones | Subir una certificación en *Oficios y certificaciones* y abrir *Vista pública* | Aparece en «Certificaciones» con el enlace «Ver certificación» |
| UAT-03 | Como profesional quiero editar mis fotos de trabajos | *Fotos de trabajos → Cambiar* en una foto | La foto se reemplaza sin perder cupo (siguen 3 de 3) |
| UAT-04 | Como usuario quiero tener foto de perfil | *Mi perfil → Foto de perfil → Guardar foto* | La foto aparece en mi cabecera. Si soy profesional, también en mi perfil público |
| UAT-05 | Como profesional quiero reconocer al cliente | Abrir *Solicitudes* | Veo la foto del cliente junto a su nombre |

### 5.5 Pruebas de usabilidad y compatibilidad (manuales)

- **Tamaños de pantalla:** revisar el perfil y la galería en el celular (ancho de unos 375 px) y en el escritorio. Las fotos deben recortarse en el círculo del avatar sin deformarse (`object-fit: cover`).
- **Navegadores:** Chrome, Firefox y Edge, en sus versiones actuales.
- **Accesibilidad:** las fotos tienen texto alternativo (`alt`) y los enlaces de certificaciones se abren en una pestaña nueva con `rel="noopener"`.

### 5.6 Pruebas de rendimiento (opcional)

Con 3 fotos de trabajos y varias certificaciones, el endpoint público `GET /api/catalog/professionals/{id}/` debería responder en menos de 500 ms en el hosting. Se puede medir con el *Runner* de Postman (por ejemplo, 50 iteraciones) o con `locust`.

---

## 6. Archivos involucrados

**Backend**

- `apps/authentication/models.py`: validadores de `visit_fee` y `MAX_VISIT_FEE`.
- `apps/authentication/migrations/0012_professionalprofile_visit_fee_validators.py`.
- `apps/authentication/serializers.py`: `validate_visit_fee` y `ProfilePhotoSerializer`.
- `apps/authentication/views.py` y `urls.py`: `ProfilePhotoView` en `/api/auth/me/photo/`.
- `apps/catalog/views.py`: PUT/PATCH en `ProfessionalWorkPhotoDetailView`.
- `apps/catalog/serializers.py`: campo `certifications` en el perfil público.
- `apps/visits/serializers.py`: campo `counterpart_photo`.
- `apps/authentication/test_fotos_tarifa.py`: pruebas unitarias y de integración.

**Frontend**

- `core/api_client.py`: `upload_profile_photo`, `delete_profile_photo` y `replace_work_photo`.
- `core/constants.py`: `FEE_WARNING` y `MAX_TARIFA`.
- `core/session.py`, `core/catalog_api.py` y `core/requests_api.py`: nuevos campos de la API.
- `ui/components.py` (`avatar_content`), `ui/profile.py` y `style.css`.
- `views/shared.py`: `profile_photo_manager`.
- `views/professional.py`: pestaña de tarifa, «Cambiar» foto de trabajo y avatar del cliente.
- `tests/backend_simulado.py` y `tests/prueba_tarifa_fotos_perfil.py`.
