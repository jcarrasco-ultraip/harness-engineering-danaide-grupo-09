# Tareas de MDA-10 — Consulta y filtrado de incumplimientos

[Spec](spec.md) · [Plan](plan.md) · [Forma de trabajo](../../constitution.md#forma-de-trabajo)

T01 y T02 pueden partir en paralelo de `MDA-10-consulta-incumplimientos`
con MDA-6 incorporada. T01 se ocupa de las respuestas y T02 de los parámetros
y la selección. Coordinar los cambios en `app/tickets.py` y las pruebas de
OpenAPI. Para T03, partir de la rama de fase con ambas tareas integradas.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Mostrar las marcas | — | Exponer los booleanos en detalle y listado. Probar las cuatro combinaciones, el SLA vencido sin marca, lecturas sin efectos, alta intacta y contratos completos tras reiniciar. Verificar el detalle propio, el 404 indistinguible y las denegaciones sin datos. | R1, R4, R5, R6, R8 |
| T02 — Filtrar el listado autorizado | — | Validar y aplicar ambos filtros antes del conteo. Probar por identificadores y totales la omisión, valores falsos, combinación con filtros previos, orden, página vacía y cambios concurrentes. Cubrir los ejemplos de 422, permisos y aislamiento descritos abajo. | R2, R3, R4, R5, R6, R7, R9 |
| T03 — Verificar el flujo completo con MDA-6 | T01, T02 | Ejecutar la prueba de integración del plan con el verificador real. Contrastar detalle, filas, totales y visibilidad entre clientes antes y después de dos ciclos. Documentar ejemplos en README, comprobar OpenAPI y ejecutar la suite completa. | R1, R2, R6, R7 |

## Casos de aceptación de T02

- Rechazar valores vacíos, mayúsculas, números y repeticiones, incluso iguales.
  Comprobar todos los nombres devueltos en los [ejemplos del spec](spec.md#ejemplos-de-validación-del-listado).
  Para soporte, combinar un cliente inexistente con otro error de consulta.
- Probar sin sesión, con sesión inválida o vencida (401) y con operaciones
  (403), incluso con filtros inválidos. Excluir tickets, marcas y totales.
- Consultar con soporte de nivel 1 tickets de nivel 3 de dos clientes.
  Comparar el listado global y el filtrado por cliente. Con marcas iguales
  para ambos clientes, comprobar las filas y el total del titular.
- Probar un identificador ajeno existente, inexistente y fuera de rango
  con marca válida e inválida (403). Repetir el propio y el ajeno en ambos
  órdenes con una marca inválida (422 por ambos campos).

## Evidencia y entrega

Usar `tests/mda_10/test_*.py` con casos `test_r<n>_<comportamiento>`.
En cada tarea registrar el fallo esperado, el resultado tras implementar y
la regresión afectada. Para T03 conservar también la evidencia de los dos
ciclos y la suite completa. Cada tarea lleva un commit `MDA-10 Tnn: <cambio>`
y un PR a la rama de fase con dependencias, enlace al spec y evidencia.

El PR de fase apunta a `main` del fork. Antes del merge, comprobar que
MDA-6 ya está integrada, actualizar la rama y revisar el diff restante.
Exigir CI aprobada y revisión de otro integrante en cada PR.
