# Tareas de MDA-7 — Tickets abiertos por nivel

[Spec](spec.md) · [Plan](plan.md) · [Forma de trabajo](../../constitution.md#forma-de-trabajo)

T01 y T02 se integraron en ese orden en `MDA-7-reportes-abiertos`
([PR de fase #59](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/59)).

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Publicar el reporte para operaciones | — | Implementar `GET /reports/open-tickets-by-level`, autorizar antes de validar los parámetros y devolver el agregado global de abiertos. Probar el contrato HTTP, las denegaciones, los datos de distintos clientes y los niveles sin tickets. | R1, R2, R3, R4, R5 |
| T02 — Verificar consistencia y solo lectura | T01 | Validar un cambio concurrente coordinado en PostgreSQL y comparar las filas completas antes y después de cada consulta. Ejercitar el reporte durante el ciclo de vida de los tickets y correr la regresión completa. | R6, R7 · regresión de R1–R5 |

Las casillas reflejan la integración en la rama de fase.

## T01 — Publicar el reporte para operaciones

- [x] **R1.** Probar ausencia de sesión, credencial malformada, token desconocido
  y sesión vencida, con y sin parámetros. Exigir 401 con el desafío Bearer y sin datos del reporte.
- [x] **R2.** Probar un cliente y soporte autenticados, con y sin parámetros.
  Exigir 403 sin datos del reporte y verificar que operaciones siga recibiendo
  las denegaciones vigentes en las rutas de tickets.
- [x] **R3.** Probar una sesión de operaciones con parámetros conocidos y
  desconocidos, vacíos, sin valor, repetidos y combinados. Exigir 422 sin datos
  del reporte ni nombres o valores de entrada en la respuesta de error.
- [x] **R4.** Crear datos sintéticos de al menos dos clientes con tickets abiertos
  en distintos niveles, incluidos tickets respondidos y con marcas de SLA.
  Incluir cerrados en niveles con y sin abiertos. Verificar por HTTP que cada
  abierto sume una sola vez en su nivel actual y que los cerrados queden excluidos.
- [x] **R5.** Comparar el cuerpo completo con los tres pares `level` y `count`,
  en orden del 1 al 3, con cantidades enteras. Probar un nivel vacío y una
  base sin tickets. Verificar que OpenAPI documente el contrato y acceso Bearer.

**Evidencia de T01.** Antes de implementar el reporte, la ruta devolvía 404
y faltaba en OpenAPI. Tras integrar el [PR #60](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/60)
y T02, la suite de MDA-7 cubrió R1–R5 y el resto de la fase en PostgreSQL
aislado con un proceso. Pasaron 11 pruebas y 26 subpruebas en 10,72 s.

## T02 — Verificar consistencia y solo lectura

- [x] **R6.** Coordinar una lectura HTTP y una conexión escritora independiente,
  siguiendo el patrón de [paginación](../../tests/test_ticket_pagination.py).
  Después de la primera lectura de tickets del GET, confirmar en una sola
  transacción un alta, un escalamiento y un cierre que cambien las tres cantidades.
  Partir de dos abiertos de nivel 2. Crear uno de nivel 1, escalar uno de
  nivel 2 a 3 y cerrar el otro de nivel 2. Verificar que la escritura se
  confirmó durante el GET y que hubo una única lectura agregada en modo
  de solo lectura con `READ COMMITTED`. Exigir (0, 2, 0) en la respuesta
  en curso y (1, 0, 1) en la siguiente.
  Acotar las esperas y retirar el enganche de prueba al terminar.
- [x] **R7.** Con el verificador detenido y vencimientos pendientes de primera
  respuesta y resolución, comparar todas las filas y columnas de tickets antes
  y después de cada GET que devuelva 200, 401, 403 o 422. Leer desde una conexión
  independiente y verificar que las marcas pendientes y los niveles se conserven.
  Comprobar que los rechazos no ejecuten el agregado.
- [x] **Regresión.** Consultar el reporte antes y después de crear tickets,
  registrar la primera respuesta, escalar manualmente y cerrar. Preparar
  soporte sintético con nivel suficiente para cerrar el ticket escalado,
  como en [MDA-9](../../tests/mda_9/test_close.py). Hacer que otro
  ticket abierto acumule un vencimiento de resolución y ejecutar un ciclo real
  con `python -m app.sla_worker --once`. Comprobar que el recuento cambie al
  nivel confirmado y que el cierre quite el ticket del recuento. La primera
  respuesta conserva la cantidad.

**Evidencia de T02.** R6 y R7 detectaron lecturas inconsistentes y una escritura
persistida. El [PR #61](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/61)
corrigió la captura de consultas con comentarios y uniones por coma. En PostgreSQL
aislado, la suite de MDA-7 con el worker real aprobó 11 pruebas y 26 subpruebas
en 10,72 s con un proceso.
