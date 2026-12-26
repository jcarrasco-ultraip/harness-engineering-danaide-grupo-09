# Plan — MDA-9: cierre básico para el SLA de resolución

[Spec](spec.md) · [Tareas](tasks.md)

## Cierre

- Agregar a `tickets` una columna nullable `closed_at` de tipo `timestamptz`
  en el modelo y en una nueva migración posterior a `0003_ticket_first_response`.
  Los tickets abiertos existentes y nuevos quedan con fecha nula. MDA-4 usará
  esta misma columna para la resolución.
- Incorporar `POST /tickets/{id}/close` sin cuerpo. Reutilizar `SupportLevel`
  y `TicketId` de `app/tickets.py`. La operación devuelve `200` con
  `status` igual a `cerrado` y `closed_at` en UTC.
- Validar sesión y rol antes de buscar el ticket. En una transacción,
  leer nivel y estado con `SELECT … FOR UPDATE` sobre
  la misma fila que bloquea el registro de primera respuesta. Comprobar el
  nivel antes del estado. Si está abierto, actualizar únicamente `status` y
  `closed_at = clock_timestamp()` en una sola escritura y devolver los valores
  persistidos con `RETURNING`.
- Mantener los errores de MDA-8. Usar `401` para sesión inválida, `403` para
  rol o nivel insuficiente, `404` para ticket inexistente, `422` para identificador
  inválido y `409` con `ticket_closed` para el segundo cierre.

## Consulta

Agregar `closed_at` en UTC o `null` al detalle de `GET /tickets/{id}` bajo los
permisos existentes. Conservar los contratos de alta y listado. El listado
refleja el cambio de estado en su campo actual.

## Validación

Usar PostgreSQL aislado con datos sintéticos. Probar la migración desde
`0003` con tickets abiertos con y sin respuesta.

En T01, usar una fixture que parta de `migrated_legacy_ticket` y actualice
la base a `head` para las dos pruebas de API de MDA-8 sobre tickets migrados.
La de registro en `test_first_response.py` consulta todas las columnas del
modelo, incluida `closed_at` desde T01. La de detalle en
`test_first_response_detail.py` necesitará esa columna desde T03.
Mantener la prueba de migración de `test_ticket_migration.py` en `0003`.

En T02, usar conexiones independientes y comprobar la espera real por el
bloqueo de la fila antes de liberar cada operación. Usar tiempos de espera
acotados como en la prueba concurrente de MDA-8.

- Dos cierres (R2 y R7). Tomar `clock_timestamp()` justo antes de liberar
  la fila. Verificar un `200` y un `409`. La fecha devuelta por el cierre
  exitoso debe ser igual o posterior a esa muestra y coincidir con la guardada.
- Cierre y primera respuesta (R9). Si el cierre se confirma primero, la
  respuesta recibe `409 ticket_closed` y sus campos quedan nulos. Si se registra
  primero la respuesta (`201`), el cierre conserva su texto y fecha. En ambos
  órdenes el cierre devuelve `200` y el ticket queda cerrado.

Ejecutar la regresión completa desde la raíz y bajar el proyecto de pruebas
también en caso de fallo.

```sh
docker compose --project-name mesa-ayuda-mda9 --profile test down
docker compose --project-name mesa-ayuda-mda9 --profile test run --build --rm test
docker compose --project-name mesa-ayuda-mda9 --profile test down
ruff check --target-version py312 app tests migrations
python3 scripts/check_mda1_traceability.py
python3 gates/trazabilidad.py
python3 evals/eval_spec.py
```
