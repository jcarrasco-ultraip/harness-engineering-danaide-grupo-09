# Plan — MDA-8: primera respuesta al cliente

Implementar el [spec de MDA-8](spec.md) con la API y la base que ya usa MDA-1.
MDA-4 podrá tomar la fecha de primera respuesta directamente del ticket.

## Persistencia y creación

- Agregar una migración Alembic a partir de `0002_require_support_level`. En
  `tickets`, incorporar `receipt_acknowledged` con valor predeterminado `false`,
  `first_response_text` de tipo texto y `first_response_at` de tipo
  `timestamptz`. Los dos campos de la respuesta admiten `NULL` y una restricción
  exige que estén ambos presentes o ambos ausentes.
- La transacción de `POST /tickets` guarda el indicador del acuse en `true`.
  El detalle usa ese indicador para mostrar el mensaje fijo de recepción. Los
  tickets preexistentes conservan el valor `false` y ambos campos de respuesta
  vacíos. El alta conserva su contrato HTTP.

## Registro de primera respuesta

- Incorporar `POST /tickets/{id}/first-response`. Recibe `{"text": "…"}` y
  devuelve `201` con `text` y `registered_at`. La fecha sale de PostgreSQL al
  ejecutar la escritura y se devuelve en UTC. La solicitud admite solo `text`.
- Reutilizar la sesión Bearer, la validación de identificadores y el formato de
  errores de MDA-1. Exigir un agente de soporte y obtener su nivel de la
  identidad persistida. Validar que el texto sea una cadena con contenido y
  reutilizar las reglas de MDA-1 para texto UTF-8 almacenable. El agente decide
  cuál mensaje registra.
- En una transacción, bloquear la fila del ticket con `SELECT … FOR UPDATE`.
  Verificar el nivel del ticket, su estado abierto y la ausencia de primera
  respuesta antes de guardar texto y fecha en un solo `UPDATE`. El segundo
  intento concurrente observa la respuesta ya guardada y recibe un conflicto.
  La actualización escribe únicamente los dos campos de primera respuesta.
- Usar `401` para sesión inválida, `403` para rol o nivel insuficiente, `404`
  para ticket inexistente, `409` para ticket cerrado o con primera respuesta y
  `422` para entrada inválida. Los errores y registros omiten el texto enviado.

## Consulta y compatibilidad

- Ampliar solo `GET /tickets/{id}` con `receipt_acknowledgment` (texto o `null`)
  y `first_response` (`{text, registered_at}` o `null`). Usar el mismo alcance
  por identidad antes de consultar los datos. Los tickets ajenos e inexistentes
  conservan la misma respuesta para el cliente.
- Conservar los campos y esquemas de alta y listado. Ajustar las pruebas de
  detalle, reinicio y OpenAPI que hoy comparan el detalle completo con el alta
  para comprobar tanto los campos compartidos como los nuevos del detalle.

## Validación

- Usar la base PostgreSQL aislada de Compose y datos sintéticos. Registrar el
  fallo esperado y la ejecución exitosa de cada prueba de aceptación. La
  [lista de tareas](tasks.md) asigna los criterios a cada PR.
- Probar la migración con un ticket creado bajo `0002` y verificar que puede
  recibir una primera respuesta. Probar dos solicitudes simultáneas contra el
  mismo ticket y comparar el registro persistido con la respuesta exitosa.
- Al integrar, correr la suite completa de Compose, Ruff, el control de
  trazabilidad y la evaluación del spec. Usar una base limpia por corrida con
  el proyecto de pruebas dedicado.

```sh
docker compose --project-name mesa-ayuda-mda8 --profile test down
docker compose --project-name mesa-ayuda-mda8 --profile test run --build --rm test
docker compose --project-name mesa-ayuda-mda8 --profile test down
```

El cierre de la fase sigue el orden establecido en la
[constitución](../../constitution.md#forma-de-trabajo).
