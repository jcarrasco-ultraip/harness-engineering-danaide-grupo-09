# Tareas de MDA-6 — SLA vencido y escalamiento automático

[Spec](spec.md) · [Plan](plan.md) · [Origen de los criterios](../backlog.md#trazabilidad-de-la-división-de-mda-6)

La rama de fase `MDA-6-sla-vencido` parte de la partición de MDA-6 y MDA-10.
Tras integrar la partición, dirigir el PR de fase a `main` del fork. Antes
de iniciar T01, incorporar MDA-4 y MDA-5 integradas con sus dependencias
y verificar la regresión de partida.

| Tarea | Base de la rama | Criterios |
| --- | --- | --- |
| T01 — Persistir marcas y detectar incumplimientos | Fase actualizada | R1, R2, R3, R4 |
| T02 — Aplicar marcas y escalar | Fase con T01 | R2, R3, R4, R5, R6, R7, R8, R10 |
| T03 — Ejecutar y recuperar el verificador | Fase con T01 y T02 | R1, R7, R9, R10 |
| T04 — Verificar cobertura y sensibilidad de las pruebas de aceptación | Fase con T01–T03 | R1–R10 |

## T01 — Persistir marcas y detectar incumplimientos

- [x] Probar la migración desde una base vacía y desde la revisión anterior
  con tickets sintéticos abiertos y cerrados. Verificar ambas marcas falsas,
  datos originales intactos, alta nueva y descenso y reaplicación en la base
  aislada. El descenso elimina las marcas, por lo que la prueba usa datos
  descartables y no se emplea para recuperar un verificador en producción.
- [x] En `tests/mda_4/test_deadlines.py`, fijar las dos subidas de la prueba
  de migración de MDA-4 a `0005_ticket_sla_deadlines`. Esa prueba compara
  filas completas y actualmente llega a `head`. Probar en MDA-6 el paso
  desde esa revisión a la nueva, con ambas marcas y los vencimientos intactos.
  Usar `fresh_database_url` y verificar también la migración SQL sin conexión.
- [x] Comparar la detección con MDA-4 antes, exactamente en el vencimiento y
  un microsegundo después. Incluir acuse sin respuesta, cierre temprano sin
  respuesta, respuesta en plazo con el vencimiento ya pasado, eventos tardíos,
  ambos incumplimientos y una marca previa con la otra aún pendiente.
- [x] Antes de ambos vencimientos, sin primera respuesta, comparar la
  selección con `evaluate_sla` para las cuatro combinaciones de estado
  abierto o cerrado y `closed_at` presente o nulo. Solo el abierto sin
  fecha queda fuera. Ninguno incumple resolución si el cierre ocurrió
  en plazo o aún está pendiente.
- [x] Implementar migración, modelo y selección de candidatos. Verificar que
  detectar por sí solo no modifique la fila ni active marcas anticipadamente.

La regresión de partida sobre `b852e1b`, con las dependencias integradas
localmente, pasó 391 pruebas y 2 subpruebas. Las 11 pruebas nuevas fallaron
antes de implementar por la ausencia de la migración, las columnas o el
módulo de detección. La validación de T01 en PostgreSQL aislado pasó las 21
pruebas de `tests/mda_6` y `tests/mda_4/test_deadlines.py` tras el ajuste
de lint. La regresión completa pasó 402 pruebas y 2 subpruebas.

Tras el merge `daa9774`, se adaptaron las pruebas a las
[normas de pruebas](../../docs/testing.md). Las tres subpruebas de frontera
comparten tickets y comparan ambos SLA con MDA-4. Los casos adicionales
de R1–R3 distinguen el reloj de PostgreSQL con y sin candidatos, las señales
de cierre, los eventos tardíos, las marcas previas y los tres escenarios
de migración. En un contenedor descartable, sustituir `>` por `>=` en los
cortes hizo fallar la igualdad exacta. Borrar la asignación al detectar
hizo fallar la comparación de la fila completa de R4.

| Ejecución en PostgreSQL aislado | Pruebas aprobadas | Subpruebas aprobadas | Tiempo |
| --- | ---: | ---: | ---: |
| `pytest -q tests/mda_6` | 9 | 3 | 4,44 s |
| `pytest -q -n 1 tests/mda_6 tests/mda_4/test_deadlines.py` | 16 | 7 | 16,02 s |
| `pytest -q -n 4 --dist=worksteal tests` | 359 | 56 | 73,61 s |

## T02 — Aplicar marcas y escalar

- [ ] Probar primera respuesta sola, resolución sola y ambas juntas o en
  ciclos distintos. Cubrir niveles 1, 2 y 3, con y sin asignación, cerrados
  y escalamiento manual previo. Comparar la fila completa antes y después.
- [ ] Forzar un fallo antes de confirmar y repetir tras una confirmación
  cuyo resultado desconoce el verificador. Comprobar ausencia de resultados
  parciales. Hacer competir dos verificadores sobre el mismo ticket de nivel 1
  con resolución vencida. Exigir nivel final 2, una sola marca de resolución
  y asignación nula incluso al repetir después de reiniciar. Usar dos
  conexiones que ya hayan seleccionado el mismo candidato y verificar
  la espera real de la segunda mientras la primera tiene el bloqueo.
- [ ] Usar conexiones independientes y esperas acotadas en PostgreSQL.
  Comprobar bloqueo real con `pg_blocking_pids`. Probar ambos órdenes contra
  respuesta, cierre y escalamiento manual a nivel 2. Verificar el rechazo del
  agente que pierde permisos y el destino manual que ya no corresponde.
- [ ] **R10.** Tras aplicar el resultado de una detección, comprobar desde
  otra conexión que la marca y el cambio de nivel ya son visibles sin
  ejecutar una segunda detección.
- [ ] Implementar la reevaluación bajo bloqueo y la actualización indivisible.
  Repetir las regresiones de MDA-4, MDA-5, MDA-8 y MDA-9.

## T03 — Ejecutar y recuperar el verificador

- [ ] **Aceptación de R1.** Con reloj controlado y sin tráfico, provocar
  incumplimientos justo después del corte. Exigir cada par de ticket y SLA incumplido
  dentro de 60 s desde cada incumplimiento. Con 20 s de intervalo, 7 s
  de retraso y 4 s de lectura, el resultado llega a los 31 s del corte.
  Con la base disponible, agotar uno y luego dos intentos de 10 s en casos
  separados. Exigir reintentos inmediatos y recepción del resultado a más
  tardar a los 47 s y 57 s del corte, respectivamente, sin reiniciar el
  plazo ni considerar estos fallos una recuperación de R9.
- [ ] **Registro de demoras.** En una prueba independiente, inyectar una
  detección a los 61 s del incumplimiento. Verificar que el control de R1
  la clasifique fuera de plazo y que se registre el exceso de 1 s.
- [ ] **R9.** Probar arranque inmediato con pendientes anteriores al despliegue,
  reinicio del verificador mientras la API sigue disponible y reconexión.
  Exigir todos los pendientes en el primer ciclo dentro de 60 s desde que
  el verificador puede consultar los tickets, incluida la espera hasta el
  reintento. Simular conexión y lectura bloqueadas por separado.
  Verificar cancelación al vencer el presupuesto, liberación de
  recursos y detección al recuperarse. Repetir con PostgreSQL aislado.
- [ ] **R10.** Ejecutar un solo ciclo sin tráfico y detener la programación
  del siguiente. Al finalizar el trabajo del ciclo, comprobar desde otra
  conexión que las marcas y el ascenso aplicable ya están confirmados.
  Repetir tras recuperar pendientes de R9.
- [ ] **R7 y R10.** Con la siguiente selección deshabilitada, interrumpir
  la conexión después de detectar un ticket abierto de nivel 1 con resolución
  vencida. Probar por separado una reversión y una confirmación cuya respuesta
  se perdió. Al recuperar la conexión, exigir que el ciclo original termine
  sin otra selección, con marca de resolución, nivel 2 y asignación nula.
  Si se reinicia el proceso, verificar el mismo resultado en el primer
  ciclo de recuperación de R9.
- [ ] Bloquear una fila y comprobar que la próxima detección y el procesamiento
  de otros tickets continúan. Verificar que el desbloqueo y los reintentos
  dejan una sola marca por compromiso y un único ascenso cuando corresponda.
  Mantener bloqueada la fila tras detectar la primera respuesta incumplida.
  Hacer vencer la resolución y exigir su indicador en los 60 s siguientes,
  aun si el identificador ya figuraba en la selección anterior. Al liberar
  la fila, aplicar ambos cambios sin esperar otra selección.
- [ ] Agregar el proceso y el servicio de Compose. Probar la configuración,
  el arranque tras las migraciones y la ejecución real contra `db_test`.
  Medir detección y confirmación por separado. Revisar que los registros no
  expongan textos de tickets ni secretos. Documentar arranque y recuperación.

## T04 — Verificar cobertura y sensibilidad de las pruebas de aceptación

- [ ] Cruzar R1–R10 del spec con los casos de `tests/mda_6/`. Reusar los
  casos existentes, conservar la convención `test_r<n>_<comportamiento>`
  y completar los comportamientos que carezcan de una comprobación directa.
- [ ] Ejecutar cada caso nuevo o ajustado sobre la fase integrada. Si ya
  pasa, comprobar que falle por el motivo esperado al introducir una
  regresión deliberada de la regla en una copia descartable. Registrar el
  comando y la aserción que falla. Descartar la variante antes del commit.
  Si la prueba descubre un defecto vigente, documentar su reproducción
  para corregirlo por separado.
- [ ] Ejecutar los casos focalizados, la regresión afectada y la suite
  completa con PostgreSQL aislado y datos sintéticos. Adjuntar al PR de T04
  la trazabilidad R1–R10 y la evidencia de fallo y ejecución exitosa.

## Evidencia e integración

Una rama y un PR por tarea hacia `MDA-6-sla-vencido`. Escribir primero
`tests/mda_6/test_*.py` con casos `test_r<n>_<comportamiento>`. Separar
las pruebas de detección (R1), recuperación (R9) y confirmación en el mismo ciclo (R10).
Adjuntar al PR el enlace al spec, dependencias, fallo esperado, resultado
tras implementar y regresión afectada. Usar un commit `MDA-6 Tnn: <descripción>`
por tarea.

- [ ] Con T01–T03 integradas, procesar un ticket abierto de nivel 1
  sin respuesta, con ambos plazos vencidos y sin consultas previas. Comprobar ambas marcas desde otra conexión y el nivel y la
  desasignación en el detalle y listado existentes. Repetir tras reiniciar
  el verificador. Adjuntar la evidencia al PR de fase. La comprobación de
  los filtros corresponde a [MDA-10](../backlog.md#mda-10--consulta-y-filtrado-de-incumplimientos).

Verificar cobertura R1–R10 y los controles del plan. Cada PR requiere CI
aprobada y revisión de otro integrante. Mantener la casilla del backlog
abierta hasta el merge de fase.
