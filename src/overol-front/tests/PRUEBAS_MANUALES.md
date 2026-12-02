# Pruebas manuales contra el backend real

Las pruebas automáticas usan una imitación del backend. Estas se hacen a mano, con el backend Django de verdad y un navegador.
Anota en cada caso o y lo que viste.

**Etapa B:** login, bloqueo, registro, completar perfil, Mi perfil, contraseñas y sesión recordada (casos 1 a 24).
**Etapa C:** Cobertura y solicitudes (casos C1 a C17).
**Etapa C2:** suscripción con Webpay, cédula, recuperación con código, oficios del backend y asistente (casos S1 a S12).
**Etapa D:** valoraciones, reclamos y tarifa informativa (casos D1 a D7).
**Etapa E:** notificaciones y tickets de soporte (casos E1 a E5).
**Etapa F:** perfil, reputación, oficios y desarrollo profesional (casos F1 a F6).
**Etapa G:** panel del admin (casos G1 a G6).
**Etapa H:** soporte, Overil sin inventar, moderación e indicadores (casos H1 a H12).
**Etapa I:** contenidos, trazabilidad y tickets «En revisión» (casos I1 a I6, al final).

Se pueden hacer en local (`localhost:8501` con `runserver`) o en el sitio publicado (<https://overol-page.streamlit.app>, backend en Render). En el publicado, los cambios en la base se revisan en <https://overol-backend.onrender.com/admin/> y los códigos de recuperación llegan por correo (Brevo), no a la consola.

## Preparación (una vez)

```powershell
# 1. Backend (desde la carpeta backend del repositorio)
cd "C:\Users\benja\Documents\NXBe_repo\backend"
docker compose up -d                          # solo Postgres/PostGIS (Redis ya no se usa)
$env:PYTHONDONTWRITEBYTECODE = "1"
$py = "C:\Users\benja\Documents\Overol_envs\backend_venv\Scripts\python.exe"
& $py -m pip install -r documentacion\requirements.txt   # trae google-genai y transbank-sdk
& $py manage.py migrate
& $py manage.py seed_demo
& $py manage.py runserver 127.0.0.1:8000     # déjala abierta

# 2. Front (otra ventana)
cd "C:\Users\benja\Documents\NXBe_repo\overol-front"
& "C:\Users\benja\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.11_qbz5n2kfra8p0\python.exe" app.py
```

**Usuarios de `seed_demo`:** contraseña `OverolDemo123!`.

| Rol | Correo |
|---|---|
| Cliente | `cliente1@demo.overol.cl`, `cliente2@demo.overol.cl` |
| Profesional | `profesional1@demo.overol.cl` a `profesional3@demo.overol.cl` |
| Admin | `admin@demo.overol.cl` (también entra a `/admin/` de Django) |

**`backend/.env`:** además de lo de Postgres, define `PAYMENT_RESULT_URL=http://localhost:8501/` (para que Webpay vuelva al front) y, si quieres respuestas reales del asistente, la clave de Gemini. Sin esa clave, el asistente responde «no disponible» y todo lo demás funciona.

**Suscripción de los clientes de demo:** para enviar solicitudes el **cliente** necesita una suscripción vigente; `seed_demo` les da una semana a `cliente1` y `cliente2`. Para probar sin suscripción, borra en `/admin/` → Usuarios la fecha «Suscripción vigente hasta» del cliente (o págala en el caso S3). `profesional1` atiende urgencias.

**Atajo:** `powershell -ExecutionPolicy Bypass -File scripts\demo_api.ps1 -DemoListo` hace la preparación de abajo (Docker, dependencias, `migrate`, `seed_demo`, `runserver` y el front).

**Antes de empezar:** confirma que la carpeta del front **no** tiene `overol.db`, o bórralo. Al terminar, revisa que siga sin existir.

## Casos

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| 1 | Registro de cliente | «Ingresar o registrarme» → «Crear cuenta» → Cliente, datos válidos y RUT nuevo → «Crear cuenta» | Aviso «Cuenta creada correctamente». En `/admin/` → Users aparece la cuenta, con rol `CLIENT`, teléfono, dirección y comuna |
| 2 | Registro de profesional con un oficio que el backend no tiene | Profesional, oficio **Pintura**, comunas Santiago y Ñuñoa | Error: «El oficio «Pintura» todavía no está disponible…», con la lista de oficios del backend. No se crea ninguna cuenta |
| 3 | Registro de profesional | Igual, con oficio **Gasfitería** y 4 años de experiencia | Cuenta creada. En `/admin/` → Professional profiles: `coverage_communes` = Santiago y Ñuñoa, estado `PENDING`. En Professional trades: un oficio Gasfitería con 4 años |
| 4 | Contraseña débil | Registro con la contraseña `password123` | Error «La contraseña no cumple las reglas de seguridad del servidor:» con la lista de reglas |
| 5 | Correo repetido | Registro con `cliente1@demo.overol.cl` | Error «Correo: …ya existe…» |
| 6 | Login correcto | `cliente1@demo.overol.cl` con «Mantener mi sesión» marcado | Entra como cliente. El menú lateral muestra Inicio, Buscar profesionales, Mis solicitudes, Mis reclamos, Suscripción, Notificaciones, Mi perfil, Soporte y Quiénes somos. No hay barra de secciones arriba |
| 7 | Clave incorrecta | `cliente2@demo.overol.cl` con una clave equivocada | «Correo o contraseña incorrectos. Tras 3 intentos fallidos, la cuenta se bloquea por seguridad durante 5 minutos.» |
| 8 | Bloqueo | 3 claves equivocadas seguidas y después la clave correcta | «Cuenta bloqueada por intentos fallidos. Intenta de nuevo en 5 minutos» (o 4, según el tiempo). Pasados 5 minutos, entra |
| 9 | Completar perfil | En `/admin/` → Users, borra el teléfono y la dirección de `cliente2` → entra con esa cuenta | Pide «Completa tu perfil» antes de mostrar las secciones (el menú lateral solo ofrece «Cerrar sesión»). Al guardar teléfono, dirección y comuna, entra. En `/admin/` quedan guardados |
| 10 | Mi perfil del cliente | Cliente → Mi perfil → cambia la dirección → Guardar | Aviso «Tus datos fueron actualizados». En `/admin/` la dirección cambió. No aparece «Preferencia de contacto», porque el backend no la guarda para clientes |
| 11 | Mi perfil del profesional | `profesional1` → Mi perfil → preferencia «Correo electrónico», un titular y una presentación → Guardar | En `/admin/` → Professional profiles: `contact_preference`, `headline` y `bio` actualizados. Arriba dice «Tu identidad está verificada» |
| 12 | Profesional pendiente | Entra con el profesional del caso 3 | Aviso «Tu cuenta está pendiente de verificación» y no aparece en «Buscar profesionales». Apruébalo en `/admin/` (Professional profiles → `verification_status` = APPROVED) y aparece en el catálogo |
| 13 | Cambiar contraseña | Mi perfil → «Cambiar contraseña» con la actual equivocada, y después con la correcta | Primero: «La contraseña actual no es correcta». Después: «Contraseña actualizada», y la nueva clave sirve para entrar |
| 14 | Recuperar contraseña | Ver el caso S6 (ahora es con un código de 6 dígitos) | — |
| 15 | Recargar con la sesión recordada | Con el caso 6 abierto, recarga la página (F5) | Sigue dentro, sin pedir la contraseña |
| 16 | La cookie no lleva tokens | F12 → Application → Cookies → `localhost:8501` | Hay una sola cookie `overol_session`, con un valor aleatorio largo, SameSite = Lax. **No** contiene `eyJ…` (un token JWT), ni el correo ni el nombre |
| 17 | Cerrar sesión | «Cerrar sesión» en la barra lateral → recarga la página | Vuelve a la vista de visitante y al recargar no entra solo. La cookie `overol_session` desaparece |
| 18 | Cerrar y reabrir el navegador | Entra con «Mantener sesión», cierra el navegador entero y vuelve a abrir `localhost:8501` | Sigue dentro |
| 19 | Reinicio del servidor del front | Con la sesión recordada, detén el front (Ctrl+C), arráncalo de nuevo y recarga | Sigue dentro: la cookie trae el token cifrado con `OVEROL_SESSION_SECRET` (o con la clave local `.streamlit/.session_key`). Si esa clave cambió o se borró, pide iniciar sesión y la cookie vieja se borra |
| 20 | Sin «Mantener sesión» | Entra con la casilla desmarcada → recarga la página | Al recargar vuelve a la vista de visitante |
| 21 | Cuenta desactivada | Con un cliente adentro, en `/admin/` → Users desmarca **Active** (o `account_status` = DEACTIVATED con Active desmarcado) → espera 1 minuto y haz clic en cualquier sección | Se cierra la sesión con el aviso «Tu sesión terminó». Si intenta entrar: «Correo o contraseña incorrectos» |
| 21b | Cuenta suspendida | Igual, pero solo `account_status` = SUSPENDED (Active marcado) | **Limitación conocida del backend:** la sesión abierta sigue funcionando hasta que vence el token de renovación, porque SimpleJWT solo revisa `is_active`. Un ingreso nuevo sí se rechaza. Está en el pedido a Nefi |
| 22 | Admin | Entra con `admin@demo.overol.cl` | Ver la etapa G (casos G1 a G6) |
| 23 | Backend apagado | Detén runserver y recarga el front | La portada abre sin destacados. «Profesionales» muestra «No se pudo cargar el catálogo». Al intentar ingresar: «No se pudo conectar con el servidor de Overol» |
| 24 | Sin SQLite | Al terminar todo lo anterior | La carpeta del front sigue **sin** `overol.db` |

## Etapa C: Cobertura y solicitudes

**Antes de empezar:** hoy `seed_demo` no carga horario (pedido 5.1), así que ningún profesional de demo puede recibir solicitudes. El caso C1 lo arregla para `profesional1`.

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| C1 | Cobertura | `profesional1` → «Cobertura» → días Lun a Vie, de 09:00 a 18:00, comunas Santiago y Ñuñoa, disponible, tarifa 15000 → Guardar | Aviso «Cobertura, días, horario y tarifa actualizados». En `/admin/` → Professional profiles: `work_days` = ["Lunes", …, "Viernes"] (con **nombre completo**), `work_start` 09:00, `work_end` 18:00, `visit_fee` 15000 |
| C2 | Cobertura se recarga | Sal y vuelve a «Cobertura» | Muestra lo guardado en C1 (días abreviados Lun…Vie) |
| C3 | Formulario de solicitud | `cliente1` → Buscar profesionales → perfil de `profesional1` | Formulario con oficio, **especialidad** (las del profesional), comuna (solo su cobertura), fecha (un día hábil), franjas entre 09:00 y 18:00, y la dirección de `cliente1` bloqueada |
| C4 | Solicitar | Describe el trabajo → «Solicitar visita» | Aviso «Solicitud enviada». En `/admin/` → Visit requests: una solicitud PENDING con la especialidad, la fecha, la franja y la dirección |
| C5 | Duplicada | Repite C4 con el mismo profesional | Error «…Ya tienes una solicitud pendiente para este profesional.» (sin `non_field_errors` ni texto técnico) |
| C6 | Día no laboral | Elige un sábado y envía (con otro profesional configurado, o cancela antes la de C4) | Error «Fecha: La solicitud está fuera de los días de atención del profesional.» |
| C7 | Profesional sin horario | Perfil de `profesional2` (sin C1) | Aviso «todavía no configuró su horario» y sin botón «Solicitar visita» |
| C8 | Mis solicitudes | `cliente1` → «Mis solicitudes» | La solicitud aparece como **Pendiente**, con «vence el …» igual a `expires_at` del backend (72 horas después de creada; 3 horas si es urgente), y **sin** datos de contacto |
| C9 | Pestañas del profesional | `profesional1` → «Solicitudes» | Pestaña «Pendientes (1)» con la solicitud y sin datos de contacto del cliente |
| C10 | Rechazar con motivo | Rechazar → motivo «Otro» sin detalle → luego con detalle | Primero pide explicar el motivo. Después queda **Rechazada**. `cliente1` ve el motivo completo y en `/admin/` está en `rejection_reason` |
| C11 | Aceptar y contacto | Nueva solicitud de `cliente1` → `profesional1` la acepta | Queda **Aceptada**. Cada uno ve el teléfono y la dirección del otro |
| C12 | Finalizar (profesional primero) | `profesional1` → «Confirmar finalización» → `cliente1` → «Confirmar finalización» | Tras el profesional: el cliente ve **Esperando confirmación** y «Falta tu confirmación». Tras el cliente: **Finalizada** para ambos (`COMPLETED` en `/admin/`) |
| C13 | Finalizar (cliente primero) | Otra solicitud aceptada: primero confirma el cliente, después el profesional | Tras el cliente sigue **Aceptada**, con «Ya confirmaste…». Tras el profesional: **Finalizada** |
| C14 | Cancelación del profesional | Solicitud aceptada → «Cancelar solicitud» sin motivo → con motivo | Primero pide el motivo. Después queda **Cancelada** y el cliente ve el motivo |
| C15 | Cancelación del cliente | Solicitud pendiente → «Cancelar solicitud» → advertencia → **mantén presionado** el botón | Queda **Cancelada** y en `/admin/` `cancelled_by` = CLIENT. «No, mantener mi solicitud» no cancela |
| C16 | Estado cerrado por Overol | En `/admin/` cambia una solicitud a FORCED_CLOSED | El cliente la ve como **Cerrada por Overol** y el profesional, en la pestaña de cerradas |
| C17 | Profesional nuevo recibe solicitudes | Registra un profesional de **Gasfitería** marcando las especialidades «Fugas de agua» y «Destapes» (sin especialidades, el formulario no deja enviar) → en `/admin/` apruébalo (`verification_status` = APPROVED) → entra con él y configura «Cobertura» (C1) → `cliente1` abre su perfil | En `/admin/` → Professional profiles → Specialties: «Fugas de agua» y «Destapes». En el perfil, «Especialidad» ofrece esas dos y «Solicitar visita» crea la solicitud (PENDING) |

## Etapa C2: suscripción, cédula, recuperación con código, oficios y asistente

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| S1 | Suscripción vigente | `cliente1` → «Suscripción» | Estado **Vigente**, la fecha de vencimiento, monto $5.000 y el botón «Renovar con Webpay» |
| S2 | Sin suscripción | Borra la fecha de `cliente1` en `/admin/` → recarga «Suscripción». Luego abre el perfil de un profesional | Estado **Sin suscripción** y el aviso de que necesita la suscripción para solicitar visitas. El catálogo sigue mostrando a los profesionales, pero el perfil no deja enviar la solicitud y ofrece «Ir a Suscripción» |
| S3 | Pagar con Webpay (sesión recordada) | Entra con «Mantener mi sesión» → «Pagar con Webpay» → «Ir a Webpay para pagar» → en Webpay paga con la tarjeta de prueba de Transbank para el ambiente de integración (la que indica su documentación) | Pasa a Webpay en la misma pestaña. Al terminar vuelve a `localhost:8501`, abre «Suscripción» y dice «Pago confirmado…». En `/admin/` → Payment transactions: AUTHORIZED, y la fecha de vencimiento avanzó un mes. **Anota si Transbank logra volver a `127.0.0.1:8000`** (la guía del backend advierte que podría no hacerlo) |
| S4 | Pago anulado | Repite S3 y en Webpay anula la compra | Vuelve con «El pago no se completó (estado: rechazado)» y la suscripción no cambia |
| S5 | Vuelta sin sesión | Repite S3 **sin** «Mantener mi sesión» | Al volver pide iniciar sesión, con el aviso «Volviste de Webpay». Tras ingresar, muestra el resultado |
| S6 | Recuperar contraseña con código | «¿Olvidaste tu contraseña?» → `cliente1@demo.overol.cl` → «Enviar código» → copia el código de 6 dígitos que se imprime en la **ventana de runserver** → escríbelo con una contraseña nueva | Primero «recibirás un código». Con un código equivocado: «El código no es válido o ha expirado.». Con el correcto: «Contraseña restablecida» y la nueva clave sirve. Las sesiones abiertas de esa cuenta se cierran |
| S7 | Subir la cédula | Profesional nuevo (caso 3 o C17) → «Verificación» → frente PNG y reverso PDF → «Enviar documentos» | «Documentos enviados». Ambos lados figuran . En `/admin/` el perfil queda PENDING con los dos archivos |
| S8 | Archivo inválido | Sube un `.png` que en realidad sea otro tipo, o una imagen de más de 5 MB | El front lo rechaza antes de enviar |
| S9 | Mensaje de verificación | En «Verificación» escribe un mensaje → «Enviar mensaje». En `/admin/` → Verification case messages, responde | El mensaje aparece en el hilo y luego la respuesta de Overol |
| S10 | Oficios del backend | Registro de profesional | La lista tiene los **66 oficios** del backend. Con «Soldador» (sin especialidades) avisa que no recibirá solicitudes hasta tenerlas y deja registrarse; con «Gasfitería» pide especialidades |
| S11 | Asistente | `cliente1` → círculo del borde derecho → pregunta por una llave que gotea (con la clave de Gemini configurada). Cambia de sección y cierra con la X o con el círculo | Se abre un panel a la derecha con el aviso de no escribir datos personales. Responde Overil. La conversación sigue al cambiar de sección y al reabrir. Al recargar sin «Mantener sesión», el historial se pierde. Sin sesión, el panel pide iniciar sesión. En celular, el panel ocupa casi todo el ancho y el campo para escribir se ve |
| S12 | Límite y caída del asistente | Envía 6 problemas del hogar en una hora (las preguntas sobre la página no cuentan). Luego quita la clave de Gemini y reinicia runserver | La sexta: «Llegaste al límite de consultas…». Sin la clave: «El asistente no está disponible en este momento» |

## Etapa D: valoraciones, reclamos y tarifa informativa

Necesitas una solicitud **Finalizada** entre `cliente1` y `profesional1` (casos C11 y C12).

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| D1 | Evaluar al profesional | `cliente1` → «Mis solicitudes» → solicitud finalizada → «Evaluar el servicio» → notas y comentario → Enviar | «Evaluación enviada». En `/admin/` → Ratings: la valoración con autor `cliente1`. El comentario aparece en el perfil público de `profesional1` |
| D2 | Evaluar dos veces | Cierra sesión, entra de nuevo e intenta evaluar el mismo servicio | «Ya habías evaluado este servicio» (el backend lo rechaza) |
| D3 | Calificar al cliente | `profesional1` → «Solicitudes» → Finalizadas → «Calificar al cliente» | «Calificación al cliente registrada». En `/admin/` → Ratings: autor `profesional1` y destinatario `cliente1` |
| D4 | Abrir un reclamo | `cliente1` → solicitud finalizada → «Abrir un reclamo de posventa» → describe el problema | «Reclamo #N enviado». Ya no ofrece reclamar de nuevo ese servicio. Aparece en «Mis reclamos» como **Abierto** |
| D5 | El profesional responde | `profesional1` → «Reclamos» (con el contador) → responde | Queda **Respondido por el profesional**. `cliente1` ve la respuesta y en `/admin/` → Notifications hay una «Respuesta de posventa» |
| D6 | Mediación y resolución | `cliente1` → «Pedir mediación de Overol». Luego `admin@demo.overol.cl` lo resuelve: en esta etapa, desde `/admin/` o con `POST /api/claims/{id}/resolve/` | Pasa a **En mediación** y, al resolverse, a **Resuelto** con la «Resolución de Overol» |
| D7 | Sin pago de visitas | `cliente1` → «Mis solicitudes» → una solicitud **Aceptada**. Luego abre el perfil público de `profesional1` | No hay ningún botón para pagar la visita. La tarjeta y el perfil (bajo «Tarifa de visita») dicen «La tarifa se paga directamente al profesional; Overol no cobra comisión por los servicios.» |

## Etapa E: notificaciones y tickets de soporte

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| E1 | Aviso de una acción | `profesional1` acepta una solicitud de `cliente1` → `cliente1` mira su menú lateral | «Notificaciones (1)». En la pantalla: «Solicitud aceptada», marcada como **Nueva**, con el número de la solicitud |
| E2 | Marcar como leída | «Marcar como leída» en una y luego «Marcar todas como leídas» | El contador baja de inmediato. En `/admin/` → Notifications quedan con `is_read` |
| E3 | Abrir un ticket | `cliente1` → «Mis solicitudes» → «Contactar a soporte» → asunto y mensaje → «Abrir ticket» | «Ticket #N abierto». Aparece **Abierto** dentro de la solicitud. En `/admin/` → Support tickets: con la solicitud y el usuario |
| E4 | Respuesta de soporte | Resuelve el ticket con `POST /api/tickets/{id}/resolve/` (o desde el panel del admin cuando esté la etapa G) | `cliente1` ve «Soporte Overol» con la respuesta, el ticket **Resuelto** y una notificación «Ticket resuelto» |
| E5 | Cada uno lo suyo | `profesional1` revisa la misma solicitud | No ve el ticket del cliente. Puede abrir el suyo |

## Etapa F: perfil, reputación, oficios y desarrollo profesional

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| F1 | Vista pública y reputación | `profesional1` (verificado) → «Mi perfil» → «Vista pública y reputación» | Valoración promedio, cantidad de opiniones y su perfil como lo ven los clientes |
| F2 | Sin perfil público | Un profesional pendiente de verificación → la misma pestaña | Explica que aparece en el catálogo cuando aprueben su verificación (los profesionales no pagan suscripción) |
| F3 | Editar un oficio | «Oficios» → «Editar» → cambia los años, agrega una especialidad y quita otra → Guardar | En `/admin/` → Professional trades cambian los años, y el perfil queda **exactamente** con las especialidades marcadas (reemplazan a las anteriores) |
| F3b | Quitar todas las especialidades | «Editar» → desmarca todas → Guardar | Avisa que sin especialidades no recibirá solicitudes. El perfil queda sin especialidades en ese oficio (PATCH aparte con `[]`). Vuelve a dejarlas |
| F3c | Certificación | «Editar» → sube primero un `.docx`, luego un PDF de más de 5 MB y luego un PDF válido | Los dos primeros no se envían (formato y tamaño). Con el válido aparece «Certificación adjunta (pendiente de revisión) · Ver archivo», y en el perfil público, «Certificación de …» con su enlace |
| F3d | Fotos de trabajos | «Mi perfil» → «Fotos de trabajos» → sube 3 imágenes de prueba (JPG o PNG) → intenta una cuarta → elimina las 3 | Contador «x de 3». Con 3 desaparece la subida y dice «Llegaste al máximo». Las fotos se ven en «Vista pública» y en el perfil que ve un cliente. Al eliminar vuelve a «0 de 3» |
| F3e | Urgencias sin verificación | Un profesional pendiente → «Urgencias» | No ofrece activar el apartado y avisa que podrá atender urgencias cuando aprueben su verificación |
| F4 | Agregar un oficio | «Agregar un oficio» → Electricidad con una especialidad | Aparece en la lista y el profesional sale al filtrar por Electricidad en el catálogo |
| F5 | Desactivar un oficio | «Desactivar oficio» | Queda «desactivado» y deja de aparecer en ese filtro del catálogo. No se puede reactivar (falta en el backend) |
| F6 | Desarrollo profesional | «Desarrollo profesional» → abre un contenido → «Marcar como completado» | Contenidos por módulo (Tributario, Seguridad, Gestión), con los 9 de seguridad que trae la migración. Queda y en `/admin/` → Content progress se registra |

## Etapa G: panel del admin

Entra con `admin@demo.overol.cl` (rol ADMIN y `is_staff`, lo deja así `seed_demo`).

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| G1 | Menú lateral | Entra como admin | Indicadores, Verificación, Usuarios, Moderación, Reclamos, Urgencias, Contenidos, Trazabilidad, Soporte y Quiénes somos |
| G2 | Indicadores | «Indicadores» | Ver H11 y H12 |
| G3 | Verificación | «Verificación» → en la lista de pendientes, «Revisar» el profesional del caso S7 → «Ver frente» y «Ver reverso» → «Aprobar» | La lista muestra cuántos esperan revisión y qué lados de la cédula subió cada uno (10 por página). El detalle trae sus datos y oficios. Sin los dos lados: «debe cargar ambos lados…». Al aprobar vuelve a la lista, el perfil pasa a APPROVED y el profesional recibe «Resultado de verificación». Rechazar exige motivo |
| G4 | Estado de una cuenta | «Usuarios» → elige `cliente2` en «Cuenta de esta página» → **Desactivada** con motivo y la casilla de confirmación | Sin motivo o sin confirmar no cambia. En `/admin/` → Users: DEACTIVATED. `cliente2` no puede ingresar y recibe la notificación. Vuelve a dejarla Activa |
| G5 | Resolver un reclamo | «Reclamos» → el reclamo del caso D4 → escribe la resolución → «Resolver reclamo» | Pasa a **Resuelto**. `cliente1` ve la «Resolución de Overol». En `/admin/` → Admin audit logs: `resolve_claim` |
| G6 | Bandeja de soporte | «Soporte» → «Abiertos» → el ticket del caso E3 → «Ver conversación y responder» → resuelve con una respuesta | Pasa a **Resuelto** y el cliente recibe «Ticket resuelto». Aparece en el filtro «Resueltos». Ver también H4 y H5 |

## Navegación lateral y oficios de la portada

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| N1 | Solo menú lateral | Recorre las secciones como visitante, cliente, profesional y admin en escritorio | No hay barra de secciones arriba. Todo se navega desde el menú lateral, con la sección actual en ámbar y la página arriba al cambiar |
| N2 | Celular | Abre la portada a 390 px (o en un teléfono) | El menú parte cerrado y el botón «Menú» se ve arriba a la izquierda. Al abrirlo, sus botones cambian de sección. No hay scroll horizontal |
| N3 | Oficios | En la portada, revisa las categorías y pulsa «Gasfíter» y «Pasto sintético». Revisa también el filtro «Oficio» del catálogo y el selector de oficio del registro de profesional | Se ven los 54 oficios en 6 categorías, sin nombres cortados, y no aparecen los retirados (Cuidado de personas y mascotas, Aseo, Costurera, Decoración, Citófono y videoportero, Guardia, Técnico de consolas) ni en la portada ni en el filtro ni en el registro. «Gasfíter» abre el catálogo con el filtro «Gasfitería»; un oficio sin profesionales muestra el catálogo con el aviso «todavía no está disponible» |
| N4 | Buscador de la portada | En la portada escribe «gasfiter» en «¿Qué necesitas arreglar?» y pulsa «Buscar profesionales» | Abre el catálogo con ese texto en la búsqueda y el oficio en «Todas». Como visitante, «¿Eres profesional? Ofrecer mis servicios» abre el ingreso |
| N5 | Línea de tiempo | `cliente1` → «Mis solicitudes». Revisa una Pendiente, una Aceptada, una con «Esperando confirmación» y una Rechazada o Cancelada | Cada tarjeta muestra Enviada → Aceptada → Trabajo realizado → Finalizada con el paso actual en ámbar y los anteriores con ✓. Las cerradas sin finalizar muestran el paso final en rojo («Rechazada», «Cancelada», etc.). A 768 px el estado no se sale de la tarjeta |
| N6 | Diseño sin emojis | Recorre las pantallas como visitante, cliente, profesional y admin | No hay emojis salvo el logo 🦺. Las estrellas ★ y la marca ✓ se ven de un solo color. Los textos usan Inter y los títulos Manrope (con internet) |

## Etapa H: soporte, Overil sin inventar, moderación e indicadores

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| H1 | Ticket general | `cliente1` → «Soporte» → categoría «Cuenta y pagos», asunto y mensaje → enviar | Aparece en «Mis tickets» como **Abierto**, sin solicitud asociada. En `/admin/` → Support tickets: `category` = ACCOUNT. El admin recibe «Nuevo ticket de soporte» |
| H2 | Ticket de solicitud | `profesional1` → «Soporte» → categoría «Problema con una solicitud» sin elegir solicitud → enviar; luego elige una | Sin solicitud: «Indica la solicitud del problema.». Con ella se crea con `category` = REQUEST y `visit` |
| H3 | Conversación | `cliente1` → abre el ticket de H1 → «Ver conversación» → escribe un mensaje | El mensaje queda en el hilo bajo el primero (la descripción). El ticket sigue **Abierto** y el admin recibe la notificación |
| H4 | Bandeja del admin | Admin → «Soporte» → filtro de categoría «Cuenta y pagos» | Ve el ticket de H1 con nombre, correo y rol del usuario. Al responder en la conversación, `cliente1` recibe «Nuevo mensaje de soporte» |
| H5 | Reapertura | Admin resuelve el ticket de H1 → `cliente1` responde en el hilo | Pasa a **Resuelto** y, tras la respuesta del cliente, vuelve a **Abierto** |
| H6 | Apelación fuera de Soporte | «Soporte» no ofrece la categoría de apelación | Las apelaciones solo se envían desde «Urgencias» (strike → apelar) y aparecen en la bandeja como «Apelación de strike» |
| H7 | Overil: oficio que no existe | `cliente1` → Overil → «Se me trabó el ascensor del edificio» | «No puedo ayudarte con eso…» con la sugerencia de enviar un ticket y el botón «Enviar ticket a soporte». Al pulsarlo abre «Soporte» con categoría «Agregar un oficio» y el texto del problema; **no se envía hasta que la persona lo confirma** |
| H8 | Overil: preguntas de uso y de la página | Pregunta «¿cómo abro la puerta de mi refrigerador?» y luego «¿cómo funciona la suscripción?» y «hola» | La primera: «No puedo ayudarte con eso…» (no da instrucciones). Las otras: respuestas fijas sobre la página y un saludo. Ninguna gasta el límite de 5 por hora (se puede comprobar enviando más de 5) |
| H9 | Overil: animación y sugerencias | Abre Overil con el chat vacío → pulsa un chip de sugerencia | Se ven 4 chips según el rol. La respuesta aparece con tres puntos de «escribiendo» y luego se escribe de a poco |
| H10 | Moderación | Deja una calificación de `profesional1` a `cliente1` con trato 1 y un comentario con un insulto → admin → «Moderación» → «Requieren revisión» | La tarjeta muestra las alertas (trato bajo y la palabra marcada). Una frase con «trata» (que contiene «rata») no se marca. «Ocultar comentario» con motivo lo saca del perfil público y recalcula el promedio. «Volver a mostrar» lo devuelve. La sanción (Suspendida/Bloqueada/Desactivada) cambia el estado del autor y queda en Admin audit logs |
| H11 | Indicadores: KPI y gráficos | Admin → «Indicadores» | Fila de KPI (usuarios sin contar admins, profesionales verificados, solicitudes, suscripciones activas), gráfico de 12 semanas con la actual más clara, oficios más pedidos (máx. 8 + «Otros») y solicitudes por estado. Los números coinciden con `/admin/` |
| H12 | Indicadores tras un deploy | Justo después de subir un cambio de backend, abre «Indicadores» en el sitio publicado | Si Render aún no termina, puede aparecer «El recurso solicitado no existe». Esperar a «Your service is live» en Render y hacer **Reboot app** en Streamlit; luego carga bien |

## Etapa I: contenidos, trazabilidad y tickets «En revisión»

| # | Caso | Pasos | Resultado esperado |
|---|---|---|---|
| I1 | Agregar contenido | Admin → «Contenidos» → «Agregar contenido» → enlace `youtube.com/x` (sin https) → luego `https://…` con módulo Seguridad y orden 2 | Sin https: «El enlace debe empezar con http:// o https://» y no se pierde lo escrito. Con https: «Contenido … agregado», aparece en la lista como **Visible** y en `/admin/` → Professional contents |
| I2 | Editar | «Editar» en ese contenido → cambia el título → «Guardar cambios» | Se actualiza y se cierra la edición |
| I3 | Ocultar y publicar | «Ocultar» → entra como `profesional1` a «Desarrollo profesional» → vuelve como admin y «Volver a publicar» | Oculto: el profesional no lo ve, pero sigue en la lista del admin (filtro «Ocultos»). Publicado: vuelve a verse |
| I4 | Trazabilidad | Admin → «Trazabilidad» | Tabla con fecha, administrador (nombre), acción en español, objeto (p. ej. «Contenido #10») y motivo, de lo más nuevo a lo más antiguo; incluye las acciones de I1 a I3 |
| I5 | Filtros de trazabilidad | Acción «Contenido ocultado»; luego «ID de cuenta afectada» = id de `cliente2` (tras G4); luego «Desde» posterior a «Hasta» | Solo esa acción; solo los cambios de estado de esa cuenta; aviso «La fecha «Desde» es posterior a «Hasta»» |
| I6 | Ticket en revisión | Admin → «Soporte» → un ticket abierto → «Marcar «En revisión»» → `cliente1` mira su ticket → admin «Volver a «Abierto»» | El ticket pasa a **En revisión** (filtro «En revisión») y el cliente lo ve así; vuelve a **Abierto**. Ambos cambios quedan en Trazabilidad |

