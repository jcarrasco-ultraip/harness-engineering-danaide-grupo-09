# Tareas de MDA-12 — Respuestas posteriores e historial

[Spec](spec.md) · [Plan](plan.md) · [PR de fase #70](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/70)

Una rama y un PR por tarea hacia `MDA-12-respuestas-historial`.
T01 parte de la fase. T02 y T03 pueden partir del mismo commit de T01
y avanzar en paralelo. Integrar primero T01 y luego T02 y T03 en cualquier orden.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Persistencia y autor de primera respuesta | — | Migrar datos históricos y verificar autoría al registrar por MDA-8. | R2, R10 |
| T02 — Registrar respuestas posteriores | T01 | Implementar POST y probar permisos, conservación y concurrencia. | R1, R3, R4, R5, R6, R7, R8 |
| T03 — Consultar el historial | T01 | Implementar GET y comprobar orden, aislamiento y visibilidad por rol. | R9, R10, R11, R12 |

## T01 — Persistencia y autor de primera respuesta

- [x] **R2, R10.** En `tests/mda_12/test_migration.py`, migrar desde
  `0006_ticket_sla_breaches` tickets con y sin primera respuesta. Verificar
  datos intactos, autor histórico nulo incluso con asignación y tabla nueva
  vacía. Actualizar las expectativas de tablas y claves de
  `tests/test_initial_migration.py` y comprobar la paridad de modelos.
- [x] **R2.** En `tests/mda_12/test_first_response_author.py`, registrar
  por HTTP con un agente distinto del responsable. Comprobar que texto,
  fecha y autor pertenecen al envío aceptado aun con dos intentos simultáneos.
  Repetir las regresiones de MDA-8, detalle y SLA.

**Evidencia de T01.** En la base faltaba el campo de autor en ambas pruebas.
Con la migración y el registro atómico pasaron 2 pruebas en serie (0,51 s)
y la suite completa con cuatro procesos (447 pruebas y 170 subpruebas en 23,38 s).
[PR #71](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/71).

## T02 — Registrar respuestas posteriores

- [x] **R1, R7.** En `tests/mda_12/test_post_response.py`, verificar 201,
  persistencia de texto, autor y fecha con zona horaria para niveles iguales
  y superiores, con y sin responsable. Comparar ticket y mensajes previos
  completos antes y después, incluidas las fechas y marcas de SLA.
- [x] **R3–R6.** Cubrir los [rechazos](plan.md#escritura-de-respuestas-posteriores),
  incluido un ticket con solo acuse. Verificar ausencia de escrituras,
  validación del texto, rechazo de autor o fecha externos y contrato OpenAPI.
- [x] **R3, R5, R8.** En `tests/mda_12/test_response_concurrency.py`,
  comprobar dos envíos simultáneos aceptados, incluso con texto idéntico.
  Verificar el resultado al esperar detrás del cierre o de un escalamiento
  que deje al agente sin nivel suficiente. Repetir MDA-5, MDA-8 y MDA-9.

**Evidencia de T02.** En T01 faltaban POST y su contrato OpenAPI.
Con PostgreSQL aislado pasaron 12 pruebas y 12 subpruebas de MDA-12 en serie
(1,81 s) y la suite completa con cuatro procesos (457 pruebas y 182 subpruebas en 28,16 s).
[PR #72](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/72).

## T03 — Consultar el historial

- [x] **R9, R10.** En `tests/mda_12/test_response_history.py`, preparar
  respuestas posteriores directamente en la base de T01, sin depender del
  POST de T02. Verificar historial vacío, exclusión del acuse, primera
  respuesta única, orden estable ante empate, autor histórico nulo y
  autores reales tras un cambio de responsable. Incluir tickets cerrados.
- [x] **R10–R12.** Comparar las claves exactas para soporte de nivel inferior
  y cliente titular. Verificar 401, 403 y respuestas 404 idénticas para
  ticket ajeno e inexistente. Revisar OpenAPI, detalle y listado de MDA-1.

**Evidencia de T03.** En T01 faltaban GET y su contrato OpenAPI.
Con PostgreSQL aislado pasaron 6 pruebas de MDA-12 en serie (1,01 s)
y la suite completa con cuatro procesos (451 pruebas y 170 subpruebas en 26,11 s).
[PR #73](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/73).

## Integración y evidencia

- [x] En cada PR enlazar el spec, documentar dependencias y registrar fallo
  esperado, prueba aprobada y regresión afectada con duración y procesos.
  Usar nombres `test_r<n>_<comportamiento>` y un commit
  `MDA-12 Tnn: <descripción>` por tarea. Al integrarla, marcar sus casillas
  y resumir la evidencia con enlace al PR en un párrafo de hasta cinco líneas.
- [x] Tras integrar las tareas y actualizar con MDA-2, verificar el
  [flujo conjunto](plan.md#validación-e-integración), R1–R12, suite completa
  con cuatro procesos, CI y revisión de otro integrante en cada tarea. Adjuntar resultados
  a #70 y reservar la casilla del backlog para el cierre verificado.

El [PR de fase #70](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/70)
requiere CI aprobada y revisión de otro integrante sobre el commit final
antes del merge a `main`.
