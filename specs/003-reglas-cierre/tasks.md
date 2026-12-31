# Tareas de MDA-3 — Reglas adicionales de cierre

[Spec aprobado](spec.md) · [Plan](plan.md) · [PR de fase #74](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/74)

Cada tarea tendrá una rama y un PR hacia `MDA-3-reglas-cierre`.
T01 parte de la rama de fase. T02 y T03 pueden partir del mismo commit de
T01 e integrarse en cualquier orden después de ella. T04 parte de la fase
con ambas tareas integradas y actualizada con MDA-12 (#70).

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Alta y eliminación al cerrar | — | Migración, alta de seis campos, cierre atómico y regresiones del contrato. | R1, R2, R4, R6, R7, R8 |
| T02 — Detalle y privacidad | T01 | Proyección por rol, aislamiento, confidencialidad y consulta tras reinicio. | R3, R4, R5, R6, R9 |
| T03 — Integridad del cierre | T01 | Verificar persistencia, fallos, concurrencia y aislamiento entre tickets. | R7, R8, R10, R11, R12 |
| T04 — Recorrido completo de atención | T02, T03 | Validar el flujo con MDA-12 y los reportes de operaciones antes del cierre de fase. | R3, R4, R7, R8, R9 |

## T01 — Alta y eliminación al cerrar

- [x] **R1, R7.** Implementar el [esquema](plan.md#datos-por-ticket) y la
  escritura conjunta de ambos campos. Probar migración, restricciones y
  paridad con modelos. Incluir la eliminación en la transacción de MDA-9.
- [x] **R1, R2, R4, R6.** En `tests/mda_3/test_reporter_creation.py`,
  crear por cliente y soporte, verificar valores exactos y ausencia en el
  201. Cubrir contacto libre, omisión de uno o ambos campos, nulos, tipos
  inválidos, vacío, blancos y NUL. Comprobar 422 sin valores privados ni
  filas nuevas. Verificar OpenAPI y los permisos del alta.
- [x] **R7, R8.** Cerrar por HTTP y verificar ambos nulos en la base.
  Actualizar los datos sintéticos compartidos, expectativas de alta y cierre,
  ejemplos y regresiones afectadas, incluidos los tickets sin responsable
  o sin primera respuesta.

**Evidencia de T01.** El alta de cuatro campos rechazaba los dos nuevos.
Con MDA-12, pasaron en serie MDA-3, MDA-12 y esquema (32 pruebas y 26
subpruebas en 5,28 s) y la suite completa con cuatro procesos
(488 pruebas y 216 subpruebas en 23,99 s).
[PR #75](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/75).

## T02 — Detalle y privacidad

- [ ] **R3, R5.** En `tests/mda_3/test_reporter_detail.py`, contrastar
  el detalle para soporte y titular antes y después de reasignar y escalar.
  Comparar los 404 de ticket ajeno e inexistente. Cubrir 401 y 403.
- [ ] **R4, R6.** Verificar el contrato del detalle y la ausencia de ambos
  campos en las demás respuestas. Usar valores sintéticos distinguibles
  para inspeccionar errores y registros, incluido un fallo de persistencia,
  como en [las pruebas de confidencialidad](../../tests/test_confidentiality.py).
- [ ] **R9.** Comprobar que las dos claves del detalle cerrado están presentes
  con valor `null` para ambos roles antes y después de reiniciar la API
  sobre la misma base. Repetir detalle, listado y reinicio de MDA-1.

## T03 — Integridad del cierre

- [x] **R7, R8, R12.** En `tests/mda_3/test_reporter_closure.py`, comparar
  las filas completas desde otra conexión. Solo cambian estado, fecha de
  cierre y los dos campos eliminados. Usar dos tickets del mismo cliente con
  el mismo contacto y comprobar que el otro permanece intacto.
- [x] **R10.** Verificar que un cierre denegado por nivel, un reintento
  tras cerrar y un fallo antes del commit conservan el estado previo y
  los datos correspondientes. Repetir la regresión de MDA-9.
- [x] **R11.** Hacer competir dos cierres válidos sobre un mismo ticket.
  Observar el bloqueo real y comprobar un 200, un 409, una sola fecha
  persistida y ambos valores nulos. La tarea usa HTTP y la base de T01,
  sin depender del detalle de T02.

**Evidencia de T03.** Las pruebas detectaron cierres sin anonimizar y cambios en otro ticket.
Con MDA-12, pasaron en serie MDA-3, MDA-12 y esquema (36 pruebas y 26
subpruebas en 5,20 s) y la suite completa con cuatro procesos
(492 pruebas y 216 subpruebas en 32,67 s).
[PR #77](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/77).

## T04 — Recorrido completo de atención

- [ ] **R3, R4, R7–R9.** Tras #70, verificar una única punta de migraciones,
  adaptar las altas y regresiones de MDA-12 y probar en
  `tests/mda_3/test_ticket_lifecycle.py` el recorrido del backlog. Crear,
  asignar, responder a tiempo, vencer resolución, escalar automáticamente
  sin responsable, reasignar, agregar otra respuesta y cerrar. Comprobar
  visibilidad, anonimización y conservación del historial y sus autores.
- [ ] **R4, R8.** Comprobar que el ticket pasa de nivel 1 a 2 en el reporte
  de abiertos y deja de contarse al cerrar. En un período con ese único
  ticket, verificar primera respuesta cumplida y resolución incumplida en
  MDA-11. Verificar que historial y reportes omiten ambos campos.
- [ ] Ejecutar la [validación final](plan.md#validación) y adjuntar la
  evidencia de R1–R12 y la regresión completa a #74.

## Entrega y evidencia

Seguir [AGENTS.md](../../AGENTS.md#mantenimiento-de-tasksmd). Usar pruebas
`test_r<n>_<comportamiento>`, un commit `MDA-3 Tnn: <descripción>` por tarea
y un PR con enlace al spec, dependencias, fallo esperado, validación posterior
y regresión afectada. Para comportamientos existentes comprobar sensibilidad
en una copia descartable. Registrar procesos y duración. Al integrar cada
tarea marcar sus casillas y resumir su evidencia vigente con enlace al PR
en un párrafo de hasta cinco líneas. Reservar la casilla del backlog para
`cerrar-fase`.
