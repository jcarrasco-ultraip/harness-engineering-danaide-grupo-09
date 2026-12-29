# Tareas — MDA-5: escalamiento manual

[Spec aprobado](spec.md) · [Plan](plan.md)

La rama de fase `MDA-5-escalamiento-manual` parte de
[MDA-9 T03](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/32)
en `a2992e9`. Incluye T01 y T03 de MDA-9. Las pruebas de T02 de MDA-9
siguen en una rama independiente. Antes de integrar la fase, contrastar la
base con la versión integrada de MDA-9.

## T01 — Escalar un ticket y consultar el resultado

Partir de la rama de fase. Cubre R1–R6 y R8.

- [x] Probar los pasos 1 → 2 y 2 → 3 con agentes de nivel igual y superior
  al de origen. Incluir un ticket sin asignar y sin respuesta, y otro asignado
  con primera respuesta. Verificar que solo cambien nivel y asignación.
- [x] Probar sesión inválida, cliente, operaciones, nivel insuficiente,
  identificador inválido, ticket inexistente, cerrado y de nivel máximo.
  Verificar que los roles sin permiso no distingan tickets existentes de
  inexistentes.
- [x] Probar destino ausente, tipo incorrecto, valor fuera de rango, campos
  extra, salto y reintento. Repetir el destino 2 con un agente de nivel 2
  para comprobar el conflicto sin perder autorización.
- [x] Implementar la operación y documentar sus respuestas en OpenAPI.
  Verificar nivel y asignación en detalle y listado para soporte y cliente
  titular, respetando filtros, paginación y aislamiento entre clientes.

## T02 — Verificar concurrencia y permisos después del cambio

Depende de T01. Cubre R7 y R9.

- [x] Tras escalar de 1 a 2, verificar que el agente de nivel 1 aún pueda
  consultar pero ya no pueda responder, cerrar ni escalar a 3.
- [x] Ejecutar los casos de [concurrencia del plan](plan.md#concurrencia-y-validación)
  con ambos órdenes para cierre y primera respuesta. Comprobar el resultado
  de cada solicitud y los datos finales del ticket.
- [x] Correr la regresión completa, Ruff, trazabilidad y evaluación del spec.

## Evidencia por tarea

Crear una rama y un PR por tarea hacia `MDA-5-escalamiento-manual`. Si T01
sigue abierta, partir de su rama para T02 e indicar la dependencia en el PR.
Usar un commit `MDA-5 Tnn: <descripción>` por tarea.

Escribir las pruebas en `tests/mda_5/` con nombres `test_r<n>_<comportamiento>`.
Enlazar el spec en cada PR y registrar el fallo esperado, el resultado tras
el cambio y la regresión afectada. Si T01 ya satisface las pruebas de T02,
documentar el éxito inicial sin alterar el código para forzar un fallo.

### T02

Las seis pruebas nuevas pasaron en el primer intento sobre T01 (`da2fbd4`).
Las solicitudes concurrentes esperaron por la fila en PostgreSQL antes de
verificar los resultados HTTP y el estado persistido. La suite de MDA-5 pasó
18 pruebas y la regresión completa pasó 359 pruebas y 2 subpruebas. También
pasaron Ruff, la validación de Compose, los dos controles de trazabilidad y
la evaluación del spec de MDA-5 (100/100).

Se agregó el caso de dos escalamientos concurrentes al nivel 2 por un agente
de nivel 1. La primera solicitud devuelve 200 y la segunda, 403. El ticket
queda en nivel 2 y sin asignación. Con este caso, pasaron las 19 pruebas de
MDA-5 sobre PostgreSQL.
