# Tareas — MDA-8: primera respuesta al cliente

Partir de `MDA-8-primera-respuesta` para T01 y de la rama de fase actualizada
después de integrar cada dependencia. Cada tarea tiene una rama y un PR hacia
la rama de fase, un commit `MDA-8 Tnn: <descripción>` y evidencia del fallo
esperado, la prueba exitosa y la regresión afectada. [Plan](plan.md) · [Spec](spec.md)

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Persistencia del acuse y la primera respuesta | — | Migración incremental y marca de acuse al crear. Probar la migración con un ticket anterior y verificar que el alta genera el acuse con la fecha de primera respuesta todavía ausente. | R11 |
| T02 — Registro único de primera respuesta | T01 | Ruta de escritura, autorización por nivel, validación del cuerpo y registro atómico. Probar un ticket sin asignar, fecha del sistema, permisos, inexistencia, texto inválido, cierre, reintento y concurrencia. Incluir un texto genérico válido elegido por el agente. | R1–R7 |
| T03 — Detalle y regresión MDA-1 | T02 | Exponer acuse y respuesta bajo el permiso de consulta existente. Probar detalle antes y después del registro, tickets previos sin acuse, cliente ajeno, cliente titular y soporte. Actualizar las comprobaciones de detalle, reinicio y OpenAPI que dependen del contrato compartido y correr toda la suite. | R8–R10, R12 · visibilidad de R1 |

Ubicar las pruebas de aceptación en `tests/mda_8/` y nombrarlas
`test_r<n>_<comportamiento>`. Conservar en el PR de fase la evidencia de los
criterios R1–R12, la regresión MDA-1 y las comprobaciones de CI.
