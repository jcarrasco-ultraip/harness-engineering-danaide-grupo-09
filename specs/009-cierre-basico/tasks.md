# Tareas — MDA-9: cierre básico para el SLA de resolución

[Spec](spec.md) · [Plan](plan.md)

La rama de fase `MDA-9-cierre-basico` parte del [PR #29 de MDA-8](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/29)
en `460cef2`. Antes de integrar MDA-9, contrastar la base con la versión
integrada de MDA-8 para detectar diferencias.

| Tarea | Depende de | Entrega y evidencia | Criterios |
| --- | --- | --- | --- |
| T01 — Cierre y persistencia | Rama de fase | Migración, modelo y operación de cierre. Actualizar a `head` las dos pruebas de API de MDA-8 con tickets migrados según el plan. Probar tickets anteriores y nuevos, niveles igual y superior, ausencia de asignación o respuesta, fecha del servidor y conservación de los demás campos. Verificar sesión inválida, cliente y operaciones ante tickets existentes e inexistentes, nivel inferior, identificador inválido, inexistencia y cierre repetido. | R1–R6 |
| T02 — Concurrencia | T01 | Probar dos cierres simultáneos con un único éxito y fecha persistida tomada tras la espera. Forzar ambos órdenes entre cierre y primera respuesta. Si gana el cierre, verificar rechazo y campos de respuesta vacíos. Si gana la respuesta, verificar que el cierre conserva texto y fecha. | R2, R7, R9 |
| T03 — Detalle | T01 | Probar fecha nula y fecha de cierre exacta para soporte y cliente titular, aislamiento de cliente ajeno y denegación a operaciones. Ajustar las pruebas de detalle y OpenAPI afectadas. Verificar alta y listado. | R8 |

Crear una rama y un PR por tarea hacia la rama de fase. Partir de la fase
actualizada con la dependencia o de la rama de esa tarea si sigue abierta.
Usar un commit `MDA-9 Tnn: <descripción>` por tarea. En `tests/mda_9/` usar
`test_r<n>_<comportamiento>`. Adjuntar al PR el fallo esperado antes del
cambio, el resultado posterior y la regresión afectada. Si el bloqueo de
T01 ya satisface T02, documentar el resultado sin alterar la implementación
para provocar un fallo. Correr la suite completa con las tres tareas juntas.
