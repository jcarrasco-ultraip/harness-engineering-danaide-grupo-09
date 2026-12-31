# Plan de MDA-2 — Asignación y reasignación de tickets

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [PR de fase #66](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/66)

## Contrato de escritura

Para R1–R9, agregar `POST /tickets/{id}/assign` en [app/tickets.py](../../app/tickets.py).
El agente que solicita el cambio se identifica por la sesión. El cuerpo
requiere dos campos, incluso cuando su valor es `null`. El campo
`expected_assignee_id` indica qué asignación observó el agente en el detalle
o listado. El campo `assignee_id` indica cómo debe quedar el ticket.

| Operación | Cuerpo de la solicitud | Respuesta 200 |
| --- | --- | --- |
| Asignar | `{"expected_assignee_id": null, "assignee_id": 17}` | `{"assignee_id": 17}` |
| Reasignar | `{"expected_assignee_id": 17, "assignee_id": 23}` | `{"assignee_id": 23}` |
| Desasignar | `{"expected_assignee_id": 23, "assignee_id": null}` | `{"assignee_id": null}` |

Para tomar el ticket, el agente indica su propio identificador como destino.
Ambos campos admiten un entero JSON estricto de 1 a 9223372036854775807 o
`null`. Rechazar campos extra, omisiones, booleanos, decimales y cadenas.
Documentar en OpenAPI la autenticación, los campos obligatorios y anulables,
la respuesta y los errores. Conservar el contrato del alta.

## Validación y transacción

1. Usar `SupportLevel`, `TicketId`, `RequestEngine` y `_read_support_body`.
   Comprobar sesión y rol antes de leer el cuerpo. Reutilizar los errores
   de [app/main.py](../../app/main.py) sin reproducir datos enviados.
2. En una transacción del motor compartido, ampliar la proyección de
   `_lock_open_ticket` con `Ticket.assignee_id`. El mismo `SELECT FOR UPDATE`
   comprueba existencia, nivel del solicitante y estado, en ese orden.
   Comparar siempre con el nivel vigente al obtener el bloqueo.
3. Comparar `expected_assignee_id` con el responsable de la fila bloqueada,
   incluida la ausencia de responsable. Si difieren, devolver conflicto
   incluso cuando el destino pedido ya sea el actual. El agente debe
   volver a leer el ticket antes de decidir si reintenta. La comparación
   es por valor, sin historial de cambios intermedios.
4. Si el destino es distinto de `null`, comprobar en la misma transacción
   que existe una [identidad](../../app/models.py) con ese identificador,
   rol `support` y `support_level >= ticket.level`. Para desasignar basta
   con los controles anteriores. El solicitante puede ser un tercero.
5. Actualizar únicamente `assignee_id` y obtener su valor con `RETURNING`.
   Si el valor esperado, el vigente y el solicitado coinciden, devolver
   200 sin escribir tras validar los permisos y el destino. Confirmar antes
   de responder. Ante un rechazo, conservar íntegra la fila.

| Condición | HTTP | Código o detalle |
| --- | --- | --- |
| Sesión ausente, inválida o vencida | 401 | `authentication_required` y desafío Bearer |
| Rol ajeno a soporte o nivel del solicitante insuficiente | 403 | `forbidden` |
| Identificador de ticket o cuerpo inválido | 422 | Lista de errores de validación |
| Ticket inexistente | 404 | `ticket_not_found` |
| Ticket cerrado | 409 | `ticket_closed` |
| Asignación observada desactualizada | 409 | `assignment_conflict` |
| Destino inexistente, ajeno a soporte o de nivel insuficiente | 422 | Un mismo error de validación en `body.assignee_id` |

## Concurrencia e integración (R4, R6–R12)

[Ticket](../../app/models.py) ya tiene una clave foránea anulable a
`identities.id`. El detalle y el listado ya leen la asignación de la misma
fila que el nivel y las marcas. Mantener el esquema y los permisos de lectura.
El cierre, el escalamiento manual y [el verificador](../../app/sla_breaches.py)
comparten el bloqueo de la fila. Cada operación debe respetar lo confirmado
por la anterior.

| Orden de confirmación | Resultado observable |
| --- | --- |
| Dos agentes intentan tomar el mismo ticket libre | Un 200 y un 409 por conflicto. Queda a cargo quien obtuvo el 200. |
| Se reasigna de A a B y luego llega una desasignación que esperaba A | 409 por conflicto. B sigue a cargo. |
| Se asigna y luego se cierra | El cierre conserva al responsable. En orden inverso la asignación devuelve 409. |
| Se asigna y luego se escala manual o automáticamente | El ticket sube un nivel y queda libre, incluso si el responsable podía atender el nivel nuevo. |
| Se escala primero un ticket libre de nivel 1 a 2 | El solicitante de nivel 1 recibe 403. Si tiene nivel 2 y propone un agente de nivel 1, recibe 422. |
| Se marca el SLA de primera respuesta sin ascenso o se marca resolución en nivel 3 | Se conserva al responsable. |

## Estrategia de validación

Seguir [las normas de pruebas](../../docs/testing.md). Usar `auth_context`,
`session_for` y agentes sintéticos de los niveles necesarios. Obtener sus
identificadores de la base aislada. Comparar filas completas desde otra
conexión y verificar el detalle y el listado con los permisos de cada rol.

Para las pruebas de concurrencia, usar conexiones independientes y esperas acotadas.
Comprobar el bloqueo real con `pg_blocking_pids` como en
[MDA-5](../../tests/mda_5/test_escalation.py). Para SLA, preparar vencimientos
deterministas y ejecutar `detect_breaches` y `apply_breaches` como en
[MDA-6](../../tests/mda_6/test_application.py). Comprobar el resultado
persistido sin depender de tiempos de espera fijos ni del texto de los logs.

Ejecutar las pruebas focalizadas en serie sobre PostgreSQL de pruebas.
Tras integrar las tareas, repetir la suite completa con los cuatro procesos
de pytest y verificar los controles de [CI](../../.github/workflows/gates.yml).
Desde la raíz, con un proyecto de pruebas exclusivo para esta fase, usar
los siguientes comandos en una misma sesión.

```sh
(
set -e
export COMPOSE_PROJECT_NAME=mesa-ayuda-mda2-test
trap 'docker compose --profile test down' EXIT
docker compose --profile test config --quiet
docker compose --profile test build test
docker compose --profile test run --rm test pytest -q tests/mda_2
docker compose --profile test run --rm test
ruff check --select E,F,W --ignore E501 .
python3 gates/trazabilidad.py
python3 evals/eval_spec.py
)
```
