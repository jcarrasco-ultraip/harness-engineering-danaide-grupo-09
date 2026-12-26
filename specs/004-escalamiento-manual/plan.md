# Plan — MDA-5: escalamiento manual

[Spec aprobado](spec.md) · [Tareas](tasks.md)

## Operación

Agregar `POST /tickets/{id}/escalate` en [app/tickets.py](../../app/tickets.py).
El cuerpo contiene solo `target_level`, un entero estricto de valor 2 o 3.
Por ejemplo, para un ticket abierto de nivel 1, `{"target_level": 2}` devuelve
`200` con `{"level": 2, "assignee_id": null}`. Documentar el contrato en OpenAPI.

1. Reutilizar `SupportLevel`, `TicketId` y la lectura segura de JSON de primera
   respuesta. Verificar la sesión y el rol antes de buscar el ticket. Rechazar
   campos extra y valores inválidos sin reproducir los datos enviados en errores.
2. En una transacción, usar `_lock_open_ticket` para obtener la fila y verificar
   existencia, nivel del agente y estado, en ese orden. Comparar el destino
   con el nivel de la fila bloqueada más uno.
3. Si coincide, actualizar solo `level` y `assignee_id` en una misma escritura.
   Devolver ambos valores persistidos con `RETURNING`. Los rechazos dejan la
   fila intacta.

| Resultado | HTTP | Código o detalle |
| --- | --- | --- |
| Sesión ausente o inválida | 401 | `authentication_required` |
| Rol o nivel insuficiente | 403 | `forbidden` |
| Ticket inexistente | 404 | `ticket_not_found` |
| Ticket cerrado | 409 | `ticket_closed` |
| Destino 2 o 3 incompatible con el nivel vigente, incluido el nivel máximo | 409 | `invalid_level_transition` |
| Identificador o cuerpo inválido, incluido un destino fuera de 2 y 3 | 422 | Errores de validación existentes |

El [modelo](../../app/models.py) ya admite los tres niveles y la asignación
nula. El detalle y el listado ya exponen ambos campos. No se requieren
migraciones ni cambios en las consultas.

## Concurrencia y validación

El escalamiento, la primera respuesta y el cierre comparten el bloqueo de la
misma fila. Cada solicitud comprueba el ticket al obtener el bloqueo. Para
probarlo, usar conexiones independientes en PostgreSQL aislado, confirmar la
espera real con `pg_blocking_pids` y acotar las esperas como en
[MDA-9 T02](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/31).

| Operaciones sobre un ticket abierto de nivel 1 | Resultado esperado |
| --- | --- |
| Dos solicitudes a nivel 2 por soporte de nivel 2 | Un 200 y un 409. El ticket queda en nivel 2. |
| Escalamiento primero, luego respuesta o cierre por soporte de nivel 1 | Escalamiento exitoso y segunda operación denegada con 403. El ticket sigue abierto y sin respuesta. |
| Cierre primero, luego escalamiento | El escalamiento devuelve 409 y conserva el nivel y la fecha de cierre. |
| Primera respuesta primero, luego escalamiento | Ambas operaciones tienen éxito. Se conservan texto y fecha de respuesta. |

Usar tickets sintéticos sin respuesta para estos casos. Comparar las respuestas
con la fila persistida. Ejecutar la suite completa con ambas tareas y retirar
el entorno de prueba incluso si falla.

```sh
docker compose --project-name mesa-ayuda-mda5 --profile test down
docker compose --project-name mesa-ayuda-mda5 --profile test run --build --rm test
docker compose --project-name mesa-ayuda-mda5 --profile test down
ruff check --target-version py312 app tests migrations
python3 scripts/check_mda1_traceability.py
python3 gates/trazabilidad.py
python3 evals/eval_spec.py
```
