# Tareas de MDA-11 — Cumplimiento de SLA

[Spec aprobado](spec.md) · [Plan](plan.md) · [PR de fase #62](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/62)

T01 y T02 se implementaron en paralelo desde `MDA-11-cumplimiento-sla`
y siguen pendientes de integración. Comparten el tipo `SlaEvaluation` de MDA-4.
T03 parte de la rama de fase con ambas tareas integradas y el acceso a
reportes de MDA-7 disponible según el [plan](plan.md#base-y-dependencias).

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Seleccionar y evaluar al corte | — | Leer las fechas del período en PostgreSQL y reconstruir los dos estados por ticket. Probar los límites UTC y los eventos posteriores. | R5, R6 |
| T02 — Calcular los agregados | — | Resumir un iterable de evaluaciones. Verificar recuentos, denominadores, redondeo y ausencia de casos evaluables. | R7, R8, R9, R10 |
| T03 — Publicar el reporte de operaciones | T01, T02 y MDA-7 T01 (#60) | Conectar el reporte al router de MDA-7. Verificar permisos, período, respuesta completa, confidencialidad, solo lectura y regresión. | R1, R2, R3, R4, R11, R12 · integración de R5–R10 |

## T01 — Selección y estado histórico

[PR #63](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/63) listo para revisión, SHA validado `556dac8`.
La prueba corregida detectó el intercambio de los dos tickets en una variante descartable de la consulta.
R5–R6 y regresión MDA-4 en PostgreSQL aislado, 32 pruebas y 4 subpruebas en 1,26 s (serie).
CI aprobada con 418 pruebas y 116 subpruebas en 23,30 s (4 procesos).

- [ ] **R5.** Insertar tickets sintéticos de dos clientes, abiertos y
  cerrados, justo antes del inicio, en el inicio, justo antes del corte
  y en el corte. Verificar que solo entren los dos interiores, incluido
  el del inicio. Usar estados distintos para detectar sustituciones.
- [ ] **R6.** Comprobar los dos estados por ticket con fechas fijas.
  Cubrir evento puntual y tardío, ausencia antes y después de vencer,
  vencimiento exacto al corte y cierre sin respuesta dentro del plazo.
  Repetir con respuesta o cierre en el corte y después, y con marcas
  posteriores. Los estados históricos deben coincidir con los originales.

## T02 — Recuentos y porcentaje

[PR #64](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/64) listo para revisión, SHA revisado `5ac66da`.
La prueba inicial falló al importar el módulo ausente según la evidencia del PR.
R7–R10 y regresión MDA-4 en PostgreSQL aislado, 31 pruebas y 4 subpruebas en 1,21 s (serie).
CI aprobada con 417 pruebas y 116 subpruebas en 25,20 s (4 procesos).

- [ ] **R7.** Para los cinco tickets del spec, exigir los recuentos
  (cumplidos, incumplidos, pendientes) de (2, 2, 1) y (1, 2, 2).
  Verificar que cada grupo sume cinco y que los estados ausentes valgan cero.
- [ ] **R8.** Exigir denominadores 4 y 3 para esos mismos grupos.
  Comprobar que sumar un ticket con ambos SLA pendientes conserve ambos
  denominadores.
- [ ] **R9.** Verificar porcentajes numéricos de 33,33 para 1 de 3,
  3,13 para 1 de 32 (empate) y 0 para 0 de 1.
- [ ] **R10.** Comprobar ambos porcentajes nulos con entrada vacía.
  Con una respuesta cumplida y resolución pendiente, exigir 100 y
  `null`, respectivamente, con los denominadores 1 y 0.

## T03 — Contrato HTTP y regresión

[PR #65](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/65) listo para revisión, SHA validado `e13e32b`.
Antes de implementar, la ruta devolvía 404 y faltaba en OpenAPI.
Con #60, #63 y #64 en una copia aislada, pasaron 111 pruebas y 49 subpruebas en 7,99 s (serie).
La suite completa local pasó con 445 pruebas y 161 subpruebas en 18,36 s (4 procesos).
Validación en la rama de fase pendiente de incorporar las dependencias.

- [ ] **R1.** Probar sesión ausente, token inválido y sesión vencida,
  incluyendo un período inválido. Exigir 401, desafío Bearer y cuerpo
  de autenticación sin agregados.
- [ ] **R2.** Verificar 403 para cliente y soporte, incluso con parámetros
  inválidos. Comprobar el cuerpo de denegación y conservar los rechazos
  de operaciones en las rutas de tickets.
- [ ] **R3.** Con operaciones, exigir 422 para límite omitido, vacío o
  repetido, formato incorrecto, fecha imposible, orden invertido, período
  en curso o futuro y parámetro extra. Comparar el error completo y
  comprobar que omita los valores enviados. Fijar el reloj UTC para
  distinguir el día actual del último día completo.
- [ ] **R4.** Exigir 200 para un único día ya terminado y para un período
  vacío. En el segundo caso, exigir cuatro ceros y porcentaje `null`
  en cada grupo. Comprobar los parámetros, seguridad y respuestas de OpenAPI.
- [ ] **R11.** Comparar el JSON completo con el [contrato del plan](plan.md#contrato-http-y-permisos-r1r4-r11)
  usando dos clientes con identificadores, textos y descripciones
  distinguibles. Exigir solo las dos claves de grupo y las cinco claves
  previstas por grupo, con los tipos indicados.
- [ ] **R12.** Con el verificador detenido y un vencimiento sin marcar,
  comparar desde otra conexión las filas completas de tickets antes y
  después de cada 200, 401, 403 y 422. Incluir nivel, asignación y marcas.
- [ ] **Integración de R5–R10.** Consultar por HTTP un período con casos
  mixtos y contrastar los agregados con valores calculados a mano.
  Confirmar respuestas, cierres y marcas posteriores al corte y exigir
  el mismo informe al repetir la consulta. Correr la regresión de
  autenticación, MDA-4, MDA-7 y la suite completa.

## Entrega y evidencia

Usar una rama y un PR por tarea hacia `MDA-11-cumplimiento-sla`, con
un commit `MDA-11 Tnn: <descripción>`. Enlazar el spec, declarar las
dependencias y seguir [docs/testing.md](../../docs/testing.md). Ubicar las
pruebas en `tests/mda_11/` con nombres `test_r<n>_<comportamiento>`.
Reutilizar `auth_context`, `insert_tickets` y las fixtures de aislamiento
cuando corresponda. Conservar una aserción por cada criterio citado.

Registrar en el PR el fallo esperado antes del cambio, el resultado
posterior y la regresión, con tiempo y cantidad de procesos. Justificar
las variantes adicionales de R3, R6 y R12 por el riesgo que cubren.
Resumir la evidencia vigente por tarea en hasta cinco líneas. Integrar
por dependencias tras CI y revisión de otro integrante. Repetir la
[validación sobre la base definitiva](plan.md#validación-y-actualización-de-la-base)
antes del cierre.
