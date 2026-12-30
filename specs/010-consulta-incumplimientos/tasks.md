# Tareas de MDA-10 — Consulta y filtrado de incumplimientos

[Spec](spec.md) · [Plan](plan.md) · [Forma de trabajo](../../constitution.md#forma-de-trabajo)

T01 y T02 pueden partir en paralelo de `MDA-10-consulta-incumplimientos`
sobre la [base provisional](plan.md#base-y-alcance). T01 se ocupa de las
respuestas y T02 de los parámetros y la selección. Coordinar los cambios
en `app/tickets.py` y las pruebas de OpenAPI. Para T03, partir de la rama
de fase con ambas tareas integradas.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Mostrar las marcas | — | Exponer ambas marcas en detalle y listado, con mapeo explícito desde la fila y esquemas de respuesta actualizados en OpenAPI. | R1, R4, R5, R6, R8 |
| T02 — Filtrar el listado autorizado | — | Validar y aplicar ambos filtros antes del conteo, conservar el aislamiento y documentar los parámetros en OpenAPI. | R2, R3, R4, R5, R6, R7, R9 |
| T03 — Verificar el flujo completo con MDA-6 | T01, T02 | Probar dos ciclos con el verificador real desde la CLI, comprobar OpenAPI, documentar ejemplos en README y ejecutar la regresión completa. | R1, R2, R6, R7 |

## T01 — Mostrar las marcas

- [x] **R1.** Probar las cuatro combinaciones de marcas como booleanos en
  detalle y listado, incluido un ticket cerrado. Verificar que marcas, nivel
  y asignación coincidan con la misma fila confirmada. Para un vencimiento
  pendiente de verificación, comprobar el incumplimiento en `sla` con la
  marca todavía falsa. Comparar la fila completa antes y después de los GET.
- [x] **R4, R5, R6 y R8.** Verificar el detalle del titular y la consulta
  de soporte a tickets de distintos clientes y niveles. Comparar el 404 de
  ticket ajeno con el de ticket inexistente. En detalle y listado, probar
  401 sin sesión o con sesión inválida y 403 de operaciones, sin tickets,
  marcas ni totales en esas denegaciones.
- [x] **Contrato y regresión.** Confirmar en OpenAPI que ambas marcas son
  booleanos obligatorios en las respuestas de detalle y listado. Conservar
  `sla` en el detalle y el contrato del alta. Actualizar las comparaciones
  completas de detalle, listado, paginación y reinicio, incluidas las
  expectativas afectadas de MDA-4, MDA-5, MDA-8 y MDA-9.
- [x] **Evidencia.** Registrar el fallo esperado de las pruebas nuevas
  antes del cambio, el resultado tras implementar y la regresión de los
  contratos afectados.
  Con las pruebas nuevas sobre `5cf78c0`, fallaron 3 por la ausencia de las
  marcas en el detalle o en OpenAPI y pasaron 5. Con el cambio, pasaron los
  8 casos nuevos y 256 de regresión sobre PostgreSQL aislado.

  Al sincronizar con `8d1621e`, el listado con `TicketResponse` devolvió
  500 en R1/R6. Con `TicketReadResponse` pasaron las 5 pruebas y 10 subpruebas
  de T01 en 10,34 s. R1/R6 comparten las cuatro combinaciones de marcas y R4
  cubre las dos rutas con sesión ausente e inválida.

  La suite con cuatro procesos tuvo 4 fallos por tiempo de espera en
  `tests/mda_6/test_worker.py` (96,68 s). Sin cambiar los límites, pasaron
  los 4 casos de `retries_the_original_cycle_with_postgresql` y
  `discards_stalled_transport` con `-n 1` (32,55 s) y las otras 402 pruebas
  y 63 subpruebas con `-n 4 --dist=worksteal` (94,03 s). Las dos tandas
  sumaron 126,58 s, por encima del objetivo de 120 s.

## T02 — Filtrar el listado autorizado

- [ ] **R2.** Probar por identificadores y totales la omisión, `true` y
  `false` para cada marca, y la combinación de ambas con filtros de MDA-1.
  Verificar el orden y desempate existentes, el corte de página y el total
  de una página vacía. Reutilizar el patrón de
  [tests/test_ticket_pagination.py](../../tests/test_ticket_pagination.py)
  para confirmar un cambio de marca entre conteo y lectura de filas.
  Comprobar la misma vista durante esa respuesta y el cambio de total y
  filas en la siguiente consulta.
- [ ] **R3.** Rechazar valores vacíos, mayúsculas, números y repeticiones,
  incluso iguales. Cubrir los [ejemplos del spec](spec.md#ejemplos-de-validación-del-listado),
  una consulta con marca, parámetro desconocido, `client_id` mal formado y
  paginación inválida, y otra de soporte con un cliente inexistente y otro
  error. Comprobar todos los parámetros afectados en un solo 422 sin tickets.
- [ ] **R4 y R5.** Probar sin sesión, con sesión inválida o vencida (401)
  y con operaciones (403), incluso con filtros inválidos. Verificar que
  las denegaciones no incluyan tickets, marcas ni totales.
- [ ] **R6 y R7.** Consultar con soporte de nivel 1 tickets de nivel 3 de
  dos clientes. Comparar el listado global y el filtrado por cliente. Con
  marcas iguales para ambos clientes, comprobar las filas y el total del
  titular, con y sin filtros de marca y en una página vacía.
- [ ] **R9.** Enviar una sola vez un `client_id` ajeno existente,
  inexistente y fuera de rango, con marca válida e inválida. Verificar
  que el 403 tenga prioridad sobre el 422 y no exponga datos. Repetir
  `client_id` con el propio y el ajeno en ambos órdenes y una marca
  inválida. Exigir un 422 que identifique ambos campos.
- [ ] **Contrato y evidencia.** Verificar en OpenAPI que ambos parámetros
  sean opcionales y admitan los textos `true` y `false`. Registrar el
  fallo esperado, el resultado tras implementar y las regresiones de
  validación, permisos y paginación, también sin filtros de marca.

## T03 — Verificar el flujo completo con MDA-6

- [ ] **R1 y R2.** Antes del primer ciclo, comprobar en el detalle ambos
  incumplimientos calculados, marcas falsas, nivel 1 y asignación vigente.
  Identificar el ticket en las filas y el total del filtro por ambas marcas
  falsas. Después de las consultas iniciales, insertar en la base un segundo
  ticket vencido de otro cliente con las mismas condiciones. Ejecutar
  `python -m app.sla_worker --once` sin nuevas consultas HTTP según el patrón de
  [tests/mda_6/test_worker.py](../../tests/mda_6/test_worker.py). Después
  del ciclo, verificar las dos marcas verdaderas, nivel 2 y asignación
  nula en detalle y listado. Comprobar por filas y totales la salida del
  filtro de marcas falsas y la entrada al de marcas verdaderas.
- [ ] **R1.** Verificar desde otra conexión el mismo resultado en el
  segundo ticket vencido antes de consultarlo por HTTP. Ejecutar la CLI
  por segunda vez y comprobar que ambos tickets conservan las marcas, el
  nivel 2 y la asignación nula.
- [ ] **R6 y R7.** Contrastar el detalle, las filas y los totales visibles
  para soporte y las filas y totales de cada cliente antes del primer
  ciclo (solo el primer ticket) y después de cada ciclo (ambos). Conservar el aislamiento por cliente al
  pasar del filtro por marcas falsas al de verdaderas.
- [ ] **Contrato y documentación.** Comprobar juntos los esquemas de
  respuesta de T01 y los parámetros de T02 en OpenAPI. Documentar en el
  README ejemplos de consulta con las marcas.
- [ ] **Evidencia.** Registrar el resultado inicial de la prueba sobre
  T01 y T02 integradas. Si ya pasa, conservar ese resultado sin provocar
  un fallo artificial, como en [MDA-9](../009-cierre-basico/tasks.md).
  Adjuntar la comprobación de los dos ciclos y la suite completa.

## Evidencia y entrega

Escribir primero las pruebas de aceptación en `tests/mda_10/test_*.py` con
casos `test_r<n>_<comportamiento>`. Cada tarea lleva un commit
`MDA-10 Tnn: <cambio>` y un PR a la rama de fase con sus dependencias, el
enlace al spec y la evidencia de los criterios correspondientes.

Antes de integrar el PR #54 a `main`, completar la
[consolidación de la base](plan.md#base-y-alcance), repetir la regresión y
revisar el diff propio de MDA-10. Adjuntar la trazabilidad de R1–R9 en el
PR de fase e incluir la casilla marcada al verificar el cierre. Exigir CI
aprobada y revisión de otro integrante en cada PR.
