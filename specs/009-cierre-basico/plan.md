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
- En una transacción, leer nivel y estado con `SELECT … FOR UPDATE` sobre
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
`0003` con tickets abiertos con y sin respuesta. Para la concurrencia usar
conexiones independientes y controlar el orden con el bloqueo de fila de
MDA-8. Comparar el resultado HTTP con la fila persistida en ambos órdenes.

La prueba de detalle de tickets antiguos de MDA-8 usa `migrated_legacy_ticket`,
que termina en `0003`. Llevar esa base a `head` antes de consultar el detalle
en esa prueba. Conservar la prueba específica de la migración a `0003`.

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
