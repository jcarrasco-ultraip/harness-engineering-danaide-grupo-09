# Plan de MDA-12 — Respuestas posteriores e historial

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [PR de fase #70](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/70)

## Persistencia y primera respuesta

Agregar una revisión Alembic después de `0006_ticket_sla_breaches` y reflejar
el esquema en [los modelos](../../app/models.py). Conservar las migraciones
integradas y los campos de primera respuesta que usan el detalle y el SLA.

| Dato | Decisión |
| --- | --- |
| `tickets.first_response_author_id` | Referencia opcional a `identities.id`. Si tiene valor, debe existir primera respuesta. Los registros anteriores conservan `NULL`, incluso con responsable. |
| `ticket_responses` | Solo respuestas posteriores. Clave `id` generada, referencias `ticket_id` y `author_id` a tickets e identidades, `text` y `registered_at` con zona horaria. Todos obligatorios. |
| Orden | Índice por `(ticket_id, registered_at, id)`. Admitir textos y fechas repetidos. El identificador interno desempata instantes iguales. |

En [register_first_response](../../app/tickets.py), obtener
`TicketIdentity.identity_id` de la sesión y guardar autor, texto y fecha
en el mismo UPDATE bajo el bloqueo de MDA-8. Mantener la respuesta HTTP
actual, la inmutabilidad y el rechazo de un segundo registro.
No deducir autores a partir de la asignación.

## Escritura de respuestas posteriores

`POST /tickets/{id}/responses` recibe `{"text":"Seguimos revisando el caso."}`.
Devuelve 201 con `text`, `registered_at` en UTC y `author_id`. Documentar
cuerpo, respuestas y errores en OpenAPI. Usar la autorización de soporte
antes de leer el cuerpo y la validación estricta de `FirstResponseRequest`
de MDA-8. Rechazar campos extra, incluidos autor y fecha enviados por el cliente.

En una transacción, reutilizar `_lock_open_ticket` para comprobar existencia,
nivel y estado vigentes después de esperar el bloqueo. Exigir primera respuesta.
Insertar una fila con el agente autenticado y `clock_timestamp()` al insertar.
Devolver los valores persistidos. Conservar intacta la fila del ticket.
Cada envío válido agrega un mensaje, aunque repita el texto de otro.

| Situación | Resultado sin escritura |
| --- | --- |
| Sesión ausente o inválida | 401 |
| Rol ajeno a soporte o nivel insuficiente | 403 |
| Identificador o cuerpo inválido | 422 según el contrato de MDA-8 |
| Ticket inexistente | 404 `ticket_not_found` |
| Ticket cerrado | 409 `ticket_closed` |
| Abierto sin primera respuesta | 409 `first_response_required` |

Si se confirma primero el cierre, rechazar la respuesta pendiente. Si se
confirma primero el ascenso, evaluar el nivel nuevo. Una reasignación no
impide responder ni modifica la autoría. Dos envíos válidos se serializan
sobre el mismo ticket y ambos quedan registrados.

## Lectura y privacidad

`GET /tickets/{id}/responses` devuelve 200 con `{"items":[]}` cuando aún
no hay primera respuesta. Incluir todas las respuestas también tras el cierre.
Dejar el acuse automático en el detalle. Mantener sin cambios el detalle
y el listado existentes.

Aplicar `TicketIdentity` y `_scope_ticket_query` como en el detalle. Consultar
el ticket autorizado y sus respuestas en una sola sentencia con unión externa
por ticket. Distinguir un ticket sin mensajes de uno fuera del alcance.
Ante ausencia de fila devolver el mismo 404 para inexistente y cliente ajeno.
Conservar 401 para sesión ausente o inválida y 403 para operaciones.

Emitir la primera respuesta una vez y luego las posteriores por
`registered_at ASC, id ASC`. Usar modelos de salida separados y reflejarlos
en OpenAPI. Para soporte de cualquier nivel incluir `text`, `registered_at`
en UTC y `author_id` (nulo si el autor histórico se desconoce). Para clientes
proyectar solo texto y fecha, sin clave de autor ni identificadores internos.
Evitar contenido de mensajes y credenciales en errores y registros.

## Validación e integración

Seguir [las normas de pruebas](../../docs/testing.md) con datos sintéticos,
PostgreSQL aislado y pruebas focalizadas en serie. Comparar lo confirmado
desde otra conexión. En concurrencia observar esperas reales con
`pg_blocking_pids` y límites de tiempo como en [MDA-5](../../tests/mda_5/test_escalation.py).
Preparar el empate de fechas de lectura con datos controlados.

T02 y T03 parten de T01. Mantener sus pruebas en archivos separados y
revisar la integración de las rutas en `app/tickets.py`. Al reunirlas, probar
por HTTP el flujo de primera respuesta, dos envíos, consulta por ambos roles,
cierre y nueva consulta. Verificar que el SLA conserva la fecha original.

Integrar la fase después de [MDA-2 #66](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/66).
Sincronizar con `origin/main` tras ese merge, revisar el bloqueo compartido
y volver a probar con cambios reales de responsable. Ejecutar la regresión
completa y los controles de [AGENTS.md](../../AGENTS.md#cómo-se-corre).
Registrar el SHA y los resultados en #70 antes de verificar el cierre.
