# Tareas — MDA-8: primera respuesta al cliente

Partir de `MDA-8-primera-respuesta` para T01 y de la rama de fase actualizada
después de integrar cada dependencia. Cada tarea tiene una rama y un PR hacia
la rama de fase, un commit `MDA-8 Tnn: <descripción>` y evidencia del fallo
esperado, la prueba exitosa y la regresión afectada. [Plan](plan.md) · [Spec](spec.md)

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Persistencia del acuse y la primera respuesta | — | Migración incremental y marca de acuse al crear. Insertar un ticket bajo `0002` usando el esquema histórico y comprobar que, tras migrar a `0003`, conserva sus datos y admite persistir la primera respuesta. Verificar que el alta genera el acuse con la fecha de primera respuesta todavía ausente. | R11 |
| T02 — Registro único de primera respuesta | T01 | Ruta de escritura, autorización por nivel, validación del cuerpo y registro atómico. Probar por HTTP un ticket sin asignar, un ticket migrado, permisos, inexistencia, texto inválido, cierre, reintento y concurrencia. Verificar que `clock_timestamp()` se evalúa después de esperar por el bloqueo y que el agente puede elegir un texto genérico válido. | R1–R7 |
| T03 — Detalle y regresión MDA-1 | T02 | Exponer acuse y respuesta bajo el permiso de consulta existente. Probar detalle antes y después del registro, tickets previos sin acuse, cliente ajeno, cliente titular y soporte. Actualizar las comprobaciones de detalle, reinicio y OpenAPI que dependen del contrato compartido y correr toda la suite. | R8–R10, R12 · visibilidad de R1 |

Ubicar las pruebas de aceptación en `tests/mda_8/` y nombrarlas
`test_r<n>_<comportamiento>`. Conservar en el PR de fase la evidencia de los
criterios R1–R12, la regresión MDA-1 y las comprobaciones de CI.
