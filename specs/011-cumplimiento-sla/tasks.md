# Tareas de MDA-11 — Cumplimiento de SLA

[Spec aprobado](spec.md) · [Plan](plan.md) · [PR de fase #62](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/62)

T01, T02 y T03 se integraron en `MDA-11-cumplimiento-sla` en ese orden.
La fase incluye `main` en `0f7a842` con el acceso de operaciones de MDA-7.
Las casillas reflejan la validación de la rama de fase en `4fbc771`.

| Tarea | Depende de | Entrega y validación | Criterios |
| --- | --- | --- | --- |
| T01 — Seleccionar y evaluar al corte | — | Leer las fechas del período en PostgreSQL y reconstruir los dos estados por ticket. Probar los límites UTC y los eventos posteriores. | R5, R6 |
| T02 — Calcular los agregados | — | Resumir un iterable de evaluaciones. Verificar recuentos, denominadores, redondeo y ausencia de casos evaluables. | R7, R8, R9, R10 |
| T03 — Publicar el reporte de operaciones | T01, T02 y MDA-7 T01 (#60) | Conectar el reporte al router de MDA-7. Verificar permisos, período, respuesta completa, confidencialidad, solo lectura y regresión. | R1, R2, R3, R4, R11, R12 · integración de R5–R10 |

## T01 — Selección y estado histórico

[PR #63](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/63) integrado.
Al inicio faltaba el módulo de lectura. El caso de R5 detectó una sustitución en el límite del período.
R5 y R6 pasaron en PostgreSQL aislado junto con la fase completa
(23 pruebas y 19 subpruebas en 5,51 s en serie).

- [x] **R5.** Insertar tickets sintéticos de dos clientes, abiertos y
  cerrados, justo antes del inicio, en el inicio, justo antes del corte
  y en el corte. Verificar que solo entren los dos interiores, incluido
  el del inicio. Usar estados distintos para detectar sustituciones.
- [x] **R6.** Comprobar los dos estados por ticket con fechas fijas.
  Cubrir evento puntual y tardío, ausencia antes y después de vencer,
  vencimiento exacto al corte y cierre sin respuesta dentro del plazo.
  Repetir con respuesta o cierre en el corte y después, y con marcas
  posteriores. Los estados históricos deben coincidir con los originales.

## T02 — Recuentos y porcentaje

[PR #64](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/64) integrado.
La primera ejecución falló al importar el módulo de agregación aún ausente.
R7–R10 pasaron en la ejecución de MDA-11 en serie
(23 pruebas y 19 subpruebas en 5,51 s).

- [x] **R7.** Para los cinco tickets del spec, exigir los recuentos
  (cumplidos, incumplidos, pendientes) de (2, 2, 1) y (1, 2, 2).
  Verificar que cada grupo sume cinco y que los estados ausentes valgan cero.
- [x] **R8.** Exigir denominadores 4 y 3 para esos mismos grupos.
  Comprobar que sumar un ticket con ambos SLA pendientes conserve ambos
  denominadores.
- [x] **R9.** Verificar porcentajes numéricos de 33,33 para 1 de 3,
  3,13 para 1 de 32 (empate) y 0 para 0 de 1.
- [x] **R10.** Comprobar ambos porcentajes nulos con entrada vacía.
  Con una respuesta cumplida y resolución pendiente, exigir 100 y
  `null`, respectivamente, con los denominadores 1 y 0.

## T03 — Contrato HTTP y regresión

[PR #65](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/65) integrado.
Antes de implementar, la ruta devolvía 404 y faltaba en OpenAPI.
Con #60, #63 y #64 integrados, pasaron R1–R12 y la regresión completa en
PostgreSQL aislado (445 pruebas y 170 subpruebas en 105,07 s con 4 procesos).

- [x] **R1.** Probar sesión ausente, token inválido y sesión vencida,
  incluyendo un período inválido. Exigir 401, desafío Bearer y cuerpo
  de autenticación sin agregados.
- [x] **R2.** Verificar 403 para cliente y soporte, incluso con parámetros
  inválidos. Comprobar el cuerpo de denegación y conservar los rechazos
  de operaciones en las rutas de tickets.
- [x] **R3.** Con operaciones, exigir 422 para límite omitido, vacío o
  repetido, formato incorrecto, fecha imposible, orden invertido, período
  en curso o futuro y parámetro extra. Comparar el error completo y
  comprobar que omita los valores enviados. Fijar el reloj UTC para
  distinguir el día actual del último día completo.
- [x] **R4.** Exigir 200 para un único día ya terminado y para un período
  vacío. En el segundo caso, exigir cuatro ceros y porcentaje `null`
  en cada grupo. Comprobar los parámetros, seguridad y respuestas de OpenAPI.
- [x] **R11.** Comparar el JSON completo con el [contrato del plan](plan.md#contrato-http-y-permisos-r1r4-r11)
  usando dos clientes con identificadores, textos y descripciones
  distinguibles. Exigir solo las dos claves de grupo y las cinco claves
  previstas por grupo, con los tipos indicados.
- [x] **R12.** Con el verificador detenido y un vencimiento sin marcar,
  comparar desde otra conexión las filas completas de tickets antes y
  después de cada 200, 401, 403 y 422. Incluir nivel, asignación y marcas.
- [x] **Integración de R5–R10.** Consultar por HTTP un período con casos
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
