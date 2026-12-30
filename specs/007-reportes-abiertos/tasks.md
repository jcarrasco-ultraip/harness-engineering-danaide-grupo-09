# Tareas de MDA-7 — Tickets abiertos por nivel

[Spec](spec.md) · [Plan](plan.md) · [Forma de trabajo](../../constitution.md#forma-de-trabajo)

T01 parte de `MDA-7-reportes-abiertos` con la base indicada en el plan.
La base de T02 figura en su sección. Cada tarea tiene su propia rama y un
PR hacia `MDA-7-reportes-abiertos` con sus dependencias.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Publicar el reporte para operaciones | — | Implementar `GET /reports/open-tickets-by-level`, autorizar antes de validar los parámetros y devolver el agregado global de abiertos. Probar el contrato HTTP, las denegaciones, los datos de distintos clientes y los niveles sin tickets. | R1, R2, R3, R4, R5 |
| T02 — Verificar consistencia y solo lectura | T01 | Validar un cambio concurrente coordinado en PostgreSQL y comparar las filas completas antes y después de cada consulta. Ejercitar el reporte durante el ciclo de vida de los tickets y correr la regresión completa. | R6, R7 · regresión de R1–R5 |

## T01 — Publicar el reporte para operaciones

- [ ] **R1.** Probar ausencia de sesión, credencial malformada, token desconocido
  y sesión vencida,
  con y sin parámetros. Exigir 401 con el desafío Bearer y sin datos del reporte.
- [ ] **R2.** Probar un cliente y soporte autenticados, con y sin parámetros.
  Exigir 403 sin datos del reporte y verificar que operaciones siga recibiendo
  las denegaciones vigentes en las rutas de tickets.
- [ ] **R3.** Probar una sesión de operaciones con parámetros conocidos y
  desconocidos, vacíos, sin valor, repetidos y combinados. Exigir 422 sin datos
  del reporte ni nombres o valores de entrada en la respuesta de error.
- [ ] **R4.** Crear datos sintéticos de al menos dos clientes con tickets abiertos
  en distintos niveles, incluidos tickets respondidos y con marcas de SLA.
  Incluir cerrados en niveles con y sin abiertos. Verificar por HTTP que cada
  abierto sume una sola vez en su nivel actual y que los cerrados queden excluidos.
- [ ] **R5.** Comparar el cuerpo completo con los tres pares `level` y `count`,
  en orden del 1 al 3, con cantidades enteras. Probar un nivel vacío y una
  base sin tickets. Verificar que OpenAPI documente el contrato y acceso Bearer.

## T02 — Verificar consistencia y solo lectura

La rama de T02 se preparó sobre el commit `d578071` del
[PR #60 de T01](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/60)
mientras ese PR seguía abierto. Su PR apunta a `MDA-7-reportes-abiertos`
y se integra después de T01.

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

### Evidencia de T02

- Las tres pruebas de `tests/mda_7/test_report_consistency.py` pasaron sobre
  T01 en PostgreSQL aislado con el perfil `test` de Docker Compose
  (5,18 s). El ciclo incluye las rutas HTTP y una ejecución real de
  `python -m app.sla_worker --once`.
- Una variante local que leyó los niveles en tres sentencias bajo
  `READ COMMITTED` devolvió HTTP 200 con el vector mixto (0, 0, 1).
  R6 falló al comparar con el vector (0, 2, 0).
- Una variante local que confirmó la marca sintética de primera respuesta
  desde otra conexión durante el GET devolvió HTTP 200. R7 falló al comparar
  las filas persistidas. Ambas variantes se ejecutaron por separado en
  PostgreSQL aislado y se descartaron.
- La regresión secuencial de `tests/mda_7`, `tests/test_auth.py` y
  `tests/test_confidentiality.py` pasó con 81 pruebas en 66,25 s. Corrió
  en un proyecto de Compose independiente mientras avanzaba la suite completa.
- La suite completa sobre PostgreSQL aislado pasó con 471 pruebas y dos
  subtests en 420,63 s con `pytest -q --durations=15 tests`. La fase usa
  la configuración secuencial de T01. El caso de T02 más lento fue el
  recorrido HTTP y CLI, con 2,30 s.
- Compose y el lint de CI aprobaron. El lint estricto del archivo nuevo
  aprobó y el de toda la base informó los mismos 33 hallazgos de T01.
  La trazabilidad encontró pruebas para R1–R7 y el eval del spec obtuvo
  100/100.

La siguiente ejecución reproduce las tres pruebas sobre una base limpia.

```sh
docker compose -p mesa-mda7-t02 --profile test run --build --rm test \
  pytest -q tests/mda_7/test_report_consistency.py
docker compose -p mesa-mda7-t02 --profile test down
```

Para repetir los controles negativos, copiar `app/reports.py` a
`/tmp/mda7-t02-variants/r6.py` y `/tmp/mda7-t02-variants/r7.py`. En la primera
copia, reemplazar la asignación de `counts` por tres llamadas a
`connection.scalar(select(func.count()).select_from(Ticket).where(...))`
dentro de la misma transacción, filtrando por estado abierto y por cada
nivel en orden. En la segunda, después de validar los parámetros y antes
del agregado, usar otro motor para ejecutar
`Ticket.__table__.update().values(first_response_breach_marked=True)`
dentro de un bloque `engine.begin()`. Los comandos montan cada copia
en un contenedor con su propia base. Cada ejecución de pytest debe salir
con código 1 por la aserción del vector en R6 o de las filas en R7.

```sh
for criterio in r6 r7; do
  docker compose -p "mesa-mda7-t02-${criterio}" --profile test run --build --rm \
    -v "/tmp/mda7-t02-variants/${criterio}.py:/app/app/reports.py:ro" \
    test pytest -q tests/mda_7/test_report_consistency.py -k "test_${criterio}"
  docker compose -p "mesa-mda7-t02-${criterio}" --profile test down
done
```

## Evidencia e integración

Escribir primero las pruebas en `tests/mda_7/` con nombres
`test_r<n>_<comportamiento>`, al menos una por criterio. Usar PostgreSQL
aislado con el perfil `test` de Docker Compose y datos sintéticos. Registrar
el fallo esperado antes de implementar, la prueba exitosa después del cambio
y la regresión afectada. Cuando una prueba de T02 ya pase sobre T01, registrar
ese resultado y comprobar que detecte una regresión en una copia local
descartable. Para R6, probar tres lecturas independientes bajo `READ COMMITTED`.
Para R7, confirmar una escritura sintética desde otra conexión durante el
GET, sin cambiar el estado HTTP esperado. Verificar que la prueba falle por
la diferencia entre filas. Descartar las variantes antes del commit.

Hacer un commit por tarea con el formato `MDA-7 Tnn: <descripción>` y adjuntar
al PR el enlace al spec, las dependencias y la evidencia de validación. Antes
del cierre, incorporar la base definitiva del plan, repetir la suite completa,
Ruff y la validación de Compose, y adjuntar al PR de fase la trazabilidad de
R1–R7. Cada PR requiere CI aprobada y revisión de otro integrante. Marcar la
casilla del backlog al verificar el cierre en el PR de fase.
