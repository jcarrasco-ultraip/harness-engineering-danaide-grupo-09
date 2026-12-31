# Tareas de MDA-2 — Asignación y reasignación de tickets

[Spec](spec.md) · [Plan](plan.md) · [PR de fase #66](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/66)

Cada tarea tendrá una rama y un PR hacia `MDA-2-asignacion-tickets`.
T02 y T03 parten de T01 ([#67](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/67)) en ramas independientes.
Integrar primero T01 conservando su commit y luego T02 y T03 en cualquier orden.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Cambiar el responsable | — | Implementar la operación y comprobar por HTTP el contrato, los permisos, los rechazos y la persistencia. | R1, R2, R3, R4, R5, R6, R7, R8, R9 |
| T02 — Verificar cambios simultáneos | T01 | Probar solicitudes concurrentes entre sí, con el cierre y con el escalamiento manual. | R4, R6, R7, R8, R9, R11 |
| T03 — Verificar consultas y SLA | T01 | Comprobar visibilidad, aislamiento y efectos del marcado con y sin escalamiento. | R9, R10, R11, R12 |

## T01 — Cambiar el responsable

- [x] **R1–R3, R9.** En `tests/mda_2/test_assignment.py`, probar asignación propia
  y a otro agente, reasignación por un tercero y desasignación. Cubrir niveles
  iguales y superiores. Comparar la respuesta y la fila completa tras cada cambio.
- [x] **R4–R7.** Verificar sesión ausente o inválida, roles sin permiso, nivel
  insuficiente, ticket inexistente y cerrado con o sin responsable. Probar
  destinos inexistentes, de otro rol o de nivel inferior. Comprobar ausencia
  de cambios y de datos sensibles en los errores.
- [x] **R8.** Probar una expectativa desactualizada, incluida una repetición
  que pide el destino ya confirmado. Distinguirla de una solicitud sin cambios
  que sí coincide con la asignación vigente.
- [x] Implementar el [contrato](plan.md#contrato-de-escritura) y su
  transacción. Verificar en OpenAPI los dos campos obligatorios y anulables.
  Probar omisión, tipos inválidos, campos extra y límites de identificadores.
  Repetir las regresiones de las operaciones que comparten el bloqueo.

**Evidencia de T01.** En `77510d1` faltaban la ruta y su contrato OpenAPI.
En PostgreSQL aislado pasaron 11 pruebas y 20 subpruebas de T01 en serie
(1,67 s) y la suite completa con cuatro procesos (433 pruebas y 171
subpruebas en 26,11 s). [PR de T01](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/67).

## T02 — Verificar cambios simultáneos

- [x] **R8, R9.** En `tests/mda_2/test_assignment_concurrency.py`, hacer competir
  dos agentes por un ticket libre y una reasignación con una desasignación
  sobre el mismo responsable inicial. Verificar la espera real, un solo éxito,
  el conflicto del segundo y la fila final desde otra conexión.
- [x] **R7, R9.** Forzar ambos órdenes entre cierre y cambio de responsable.
  Verificar que se conserve la asignación vigente al cerrar y que se rechace
  el cambio que esperaba el bloqueo si el cierre se confirmó primero.
- [x] **R4, R6, R11.** Hacer competir la asignación con el escalamiento manual.
  Si gana el ascenso, comprobar por separado los niveles del solicitante y
  del destino. Si gana la asignación, verificar que el ascenso la quite.

**Evidencia de T02.** Sin comparar la asignación esperada, las dos carreras
de R8 devolvieron 200 en la segunda solicitud en lugar de 409.
En PostgreSQL aislado pasaron 18 pruebas y 20 subpruebas de MDA-2 en serie
y la suite con cuatro procesos (440 pruebas y 171 subpruebas en 31,52 s).
[PR de T02](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/68).

## T03 — Verificar consultas y SLA

- [x] **R9, R10.** En `tests/mda_2/test_assignment_flow.py`, consultar detalle
  y listado tras asignar, reasignar y desasignar. Contrastar el identificador
  o `null` con la base para soporte y el titular. Verificar 404 para el cliente
  ajeno, su exclusión de filas y totales y el rechazo a operaciones.
- [x] **R11.** Asignar por HTTP a un agente compatible con el nivel siguiente.
  Procesar la resolución vencida y comprobar marca, ascenso y desasignación
  en la base y ambas consultas. Repetir el procesamiento y verificar que
  una nueva asignación sobreviva al reintento.
- [x] **R12.** Verificar que se registre la marca sin cambiar el responsable
  ante primera respuesta vencida sola y ante resolución vencida en nivel 3.

**Evidencia de T03.** Al ocultar el responsable falló R10. Al conservarlo
tras el ascenso automático falló R11.
En PostgreSQL aislado pasaron 15 pruebas y 20 subpruebas de MDA-2 en serie
y la suite con cuatro procesos (437 pruebas y 171 subpruebas en 31,97 s).
[PR de T03](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/69).

## Integración y evidencia

- [x] En cada PR, enlazar el spec y registrar el fallo inicial, las pruebas
  aprobadas y la regresión afectada. Si el comportamiento ya existe, verificar
  la sensibilidad del caso en una copia descartable. Usar nombres
  `test_r<n>_<comportamiento>` y un commit `MDA-2 Tnn: <descripción>` por tarea.
- [x] Con las tres tareas integradas, verificar R1–R12, ejecutar la regresión
  completa del [plan](plan.md#estrategia-de-validación) y adjuntar la evidencia
  al #66. Completar el cierre en el orden del [backlog](../backlog.md).

Al integrar cada tarea, marcar sus casillas y resumir su evidencia vigente
en un solo párrafo de hasta cinco líneas con el enlace al PR, según
[AGENTS.md](../../AGENTS.md#mantenimiento-de-tasksmd).
