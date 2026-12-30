# Plan de MDA-10 — Consulta y filtrado de incumplimientos

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [Historia](../backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos)

## Base y alcance

La rama `MDA-10-consulta-incumplimientos` tiene su
[PR de fase #54](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/54)
hacia `main` del fork. Como en [MDA-9](../009-cierre-basico/tasks.md), la
preparación y el trabajo de las tareas parten de una base apilada provisional.
La rama contiene estos ancestros de la
[división del backlog](../backlog.md#trazabilidad-de-la-división-de-mda-6)
y de [MDA-6](../006-sla-vencido/spec.md).

| PR | Commit incorporado | Cambio |
| --- | --- | --- |
| [#43](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/43) | `c4fc89d` | División del backlog |
| [#42](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/42) | `8ca0207` | Rama de fase de MDA-6 |
| [#44](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/44) | `26d9b80` | MDA-6 T01 |
| [#45](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/45) | `9588f30` | MDA-6 T02 |
| [#46](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/46) | `4f2e597` | MDA-6 T03 |

La integración formal de MDA-10 requiere que MDA-6 esté cerrada en `main`.
Seguir este orden para consolidar la base.

1. Integrar la partición del backlog (#43) a `main`.
2. Actualizar `MDA-6-sla-vencido` con ese `main` y cambiar el destino de
   su PR #42 a `main`.
3. Resolver los ajustes de base o conflictos de los PRs #44, #45 y #46 e
   integrarlos en ese orden en la rama de MDA-6 conservando su ascendencia.
4. Verificar el cierre de MDA-6 e incluir su casilla marcada en el PR #42.
   El cierre se hace efectivo al integrar #42 en `main`.
5. Sincronizar la rama de #54 con el `main` actualizado. Comparar los cambios
   definitivos de MDA-6 con los incorporados provisionalmente y resolver las
   diferencias que afecten MDA-10. Repetir la regresión sobre esa base y
   revisar que el diff de #54 contra `main` contenga solo cambios de MDA-10.
   Incluir la casilla marcada de MDA-10 en #54 al verificar su cierre.

La migración 0006 ya aporta `first_response_breach_marked` y
`resolution_breach_marked`. El verificador es responsable de registrarlas.
Las consultas leen esos valores incluso si el [SLA calculado](../005-sla-por-prioridad/spec.md)
ya indica incumplimiento. Se conservan el esquema, las escrituras, el cálculo
de plazos y las reglas de escalamiento.

## Contrato de lectura (R1)

En [app/tickets.py](../../app/tickets.py), extender la proyección de detalle
y listado para leer ambas marcas junto con el nivel y la asignación de la
misma fila. Introducir un modelo de lectura derivado de `TicketResponse`
con los dos booleanos obligatorios, sin valores por defecto que oculten una
columna ausente. El mapeo de lectura toma los campos base de
`TicketResponse.from_row` y agrega explícitamente
`row.first_response_breach_marked` y `row.resolution_breach_marked`, que el
constructor actual omite. Usar ese mapeo en `TicketListResponse.items` y
al construir `TicketDetailResponse` a partir del modelo de lectura.
Conservar el objeto `sla` solo en el detalle y `TicketResponse.from_row`
para el alta. Ningún GET ejecuta el verificador.

Actualizar en T01 los esquemas de respuesta de OpenAPI y las comparaciones
completas de JSON de detalle, listado, paginación y reinicio. Revisar las
expectativas heredadas de MDA-4, MDA-5, MDA-8 y MDA-9 que usan el alta como
referencia. Verificar las cuatro combinaciones de marcas, incluido un
ticket cerrado y un vencimiento todavía sin verificar. Comparar el estado
antes y después de leer.

## Autorización y validación (R3–R9)

Mantener la autorización de [MDA-1](../001-tickets/spec.md) en las dos rutas.
Aplicar estas reglas en orden antes de devolver datos.

1. Exigir sesión válida (401) y denegar operaciones (403), incluso con una
   consulta inválida. Restringir el detalle por cliente antes de resolver
   la existencia del ticket. Para un cliente, un ticket ajeno y uno inexistente
   producen el mismo 404. Soporte puede consultar cualquier nivel.
2. Leer los pares originales con `request.query_params.multi_items()` antes
   de la conversión escalar. Si un cliente envía un único `client_id`
   decimal positivo ajeno, responder 403 sin consultar su existencia, incluso
   fuera de rango. Si se repite, registrar el error sin elegir un valor.
3. Para listados con marcas, adaptar la validación que hoy termina al detectar
   nombres desconocidos o repetidos. Acumular también errores de valores,
   referencias de soporte, fechas, orden y paginación. Reutilizar los
   validadores existentes sin que FastAPI descarte duplicados o interrumpa
   la validación ante un `client_id` mal formado. Probar en una consulta
   con una marca la combinación de parámetro desconocido, `client_id` mal
   formado y paginación inválida. Emitir un único 422 en el formato actual
   con todos los parámetros afectados y sin tickets.
   Conservar el comportamiento previo cuando se omiten ambas marcas.

## Selección y paginación (R2, R6, R7)

Cada marca acepta una sola aparición de `true` o `false` en minúsculas.
En T02, documentar ambos parámetros opcionales en OpenAPI como cadenas
con esos dos valores literales. Distinguir la ausencia de un filtro de su
valor falso. En T03, verificar el contrato de OpenAPI completo y documentar
ejemplos de uso en el README.

Partir de `_scope_ticket_query`. Combinar mediante AND los predicados de
marca presentes y los filtros existentes antes de contar y paginar.
Mantener el orden y desempate de MDA-1. Reutilizar la consulta filtrada
y la misma transacción de solo lectura `REPEATABLE READ` para el total y
la página. Una página fuera de rango conserva el total autorizado.

## Validación de integración

Usar PostgreSQL aislado y datos sintéticos. Para T02, reutilizar el patrón
de la prueba de snapshot en [tests/test_ticket_pagination.py](../../tests/test_ticket_pagination.py).
Coordinar dos conexiones para confirmar un cambio de marca después del
conteo y antes de leer las filas. Exigir una vista coherente en la respuesta
en curso y el cambio en filas y total en la siguiente consulta. Usar
sincronización explícita en lugar de pausas fijas.

Para T03, retomar la prueba heredada de la antigua T04 y reutilizar el patrón
de ejecución de la CLI real en [tests/mda_6/test_worker.py](../../tests/mda_6/test_worker.py).
Preparar un ticket abierto, asignado, de nivel 1 y con ambos plazos vencidos.
Sin verificador de fondo, comprobar que el detalle indica incumplimiento y
el filtro por marcas falsas lo incluye. Ejecutar `python -m app.sla_worker --once`
con la base de pruebas. Comprobar ambas marcas, nivel 2 y asignación vacía en
detalle y listado filtrado por ambas marcas verdaderas. Verificar que sale del
filtro anterior. Repetir el ciclo y comprobar que conserva las marcas, el
nivel 2 y la asignación nula. Incluir otro ticket vencido sin consultas previas
para comprobar desde otra conexión que el cambio es independiente de la API.

Seguir [AGENTS.md](../../AGENTS.md) para Compose, pytest y Ruff. Ejecutar
la regresión afectada por tarea y la suite completa al integrar. Adjuntar
al PR los resultados y la trazabilidad de R1–R9.
