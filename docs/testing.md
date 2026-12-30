# Normas de pruebas

Cada prueba debe detectar un fallo concreto. Antes de agregarla, revisá los
criterios de aceptación del `spec.md` de la fase y las pruebas existentes.
Si el mismo fallo ya está cubierto, reutilizá el caso o reforzá sus aserciones.

## Cobertura y trazabilidad

- Cubrí cada criterio `R<n>` con al menos una prueba de aceptación que compruebe
  el comportamiento esperado. Incluí los casos válidos, los errores de
  validación, los permisos por rol y el aislamiento entre clientes que correspondan.
- Ubicá los archivos `test_*.py` en `tests/mda_<n>/` o sus subcarpetas. Para
  MDA-1, el [verificador de trazabilidad](../gates/trazabilidad.py) también
  reconoce los archivos directamente en `tests/`.
- Usá el formato `test_r<n>_<comportamiento>`. Si un escenario verifica varios
  criterios relacionados, podés nombrarlo `test_r1_r2_<comportamiento>`.
  Incluí una aserción que permita detectar el incumplimiento de cada criterio citado.
- Al corregir un defecto, agregá o reforzá una prueba que lo reproduzca.
  Verificá que falle por el motivo esperado antes de implementar la corrección
  y que después pasen esa prueba y la regresión afectada.
- En una integración, verificá los efectos observables que exige el criterio.
  Evitá depender del texto de los logs o de detalles internos de otro componente
  salvo que formen parte del contrato que estás probando.

## Selección de casos

Tomá **entre 1 y 3 casos por criterio** como referencia. Contá también las
variantes parametrizadas y los subtests. Si hacen falta más, explicá en el PR
qué riesgo o comportamiento distinto cubren. Conservá los casos necesarios
para detectar regresiones, aunque superen esa referencia.

- Elegí un representante por clase de equivalencia y los valores límite
  relevantes. Para un tamaño de página de 1 a 100, por ejemplo, comprobá
  los extremos y los valores inmediatamente fuera del rango.
- Usá `pytest.mark.parametrize` cuando cada variante requiera preparación
  independiente. Combiná parámetros solo si su interacción puede cambiar el resultado.
- Usá `subtests` cuando las variantes puedan compartir la preparación y cada
  una pueda ejecutarse sin depender del resultado ni de los cambios de otra.
  Identificá cada variante para que el informe permita localizar el fallo.

## Preparación de datos y aislamiento

Usá exclusivamente datos sintéticos y PostgreSQL de pruebas. Consultá primero
las [fixtures compartidas](../tests/conftest.py) y los
[helpers de autenticación y tickets](../tests/auth_helpers.py).
Si varias pruebas necesitan la misma instrumentación (por ejemplo, capturar
consultas SQL), compartila en una fixture que la retire al finalizar.

Al insertar en bloque, comprobá que se respeten los campos opcionales de
cada fila. Si SQLAlchemy toma las columnas de la primera fila, normalizá las
claves o agrupá filas compatibles sin alterar el orden ni los valores por
defecto. Al probar el helper, contrastá lo esperado con lo guardado en la base.

| Necesidad | Preparación recomendada |
| --- | --- |
| Probar una ruta con un usuario autenticado | Usá `auth_context` y `client_headers` o `support_headers`. Para otros usuarios, usá `session_for` o `session_headers`. |
| Verificar el login, la confidencialidad de credenciales o la persistencia de una sesión tras un reinicio | Ejercitá el login real cuando forme parte del comportamiento a verificar. |
| Preparar clientes, categorías e identidades | Reutilizá `seeded_auth_engine`. La carga inicial y los hashes se preparan una vez por proceso de pytest. Reservá la ejecución explícita del seed para los casos que la necesiten. |
| Preparar un listado o una página de tickets | Insertá solo las filas necesarias, en bloque con `insert_tickets`. Para validar parámetros puede bastar una sesión sin tickets. |
| Verificar SQL en una sola conexión | Usá `db_connection` y dejá que la fixture revierta la transacción. Si esperás un error SQL y necesitás continuar, usá `begin_nested()`. |
| Compartir datos confirmados entre conexiones o procesos | Usá `isolated_engine` o una fixture que dependa de ella. La limpieza se hace una vez al finalizar cada prueba. |
| Probar una migración desde un estado específico | Usá `fresh_database_url` o `fresh_migrated_engine` según el esquema inicial que necesites. |

Cada prueba debe poder correr sola, en cualquier orden y en paralelo. La suite
de Docker usa cuatro procesos de `pytest-xdist`, cada uno con su propia base.
Evitá compartir estado mutable, asumir identificadores generados o depender de
puertos fijos. En pruebas de concurrencia, usá conexiones independientes y
sincronizá las operaciones con condiciones observables y esperas acotadas.

## Tiempos de ejecución

| Alcance | Objetivo |
| --- | ---: |
| Pruebas focalizadas durante el desarrollo de una tarea | ≤ 15 s |
| Fase y regresiones afectadas | ≤ 60 s |
| Suite completa de la aplicación | ≤ 120 s |
| Validación de la fase al cierre con CI aprobada | ≤ 60 s |

Para una selección chica, empezá en serie con `pytest -q <ruta>` sobre la
base de pruebas vacía. Incluso `-n 1` agrega el arranque de un proceso de
xdist y su base aislada. Usá paralelismo si la prueba lo requiere o si
mediste una mejora. Conservá los cuatro procesos para la suite completa.

Compará el tiempo total que informa pytest con la misma selección de pruebas,
cantidad de procesos y entorno. Medí aparte la construcción de imágenes
y el arranque de Docker. En paralelo,
sumar las duraciones individuales sobreestima el tiempo transcurrido.

Los objetivos son **umbrales de revisión**. Si se superan, revisá los casos y
las fixtures más lentos con `--durations=15` y justificá en el PR cualquier
excepción por alcance o complejidad. Mantené la cobertura de los criterios.

Seguí los [comandos de ejecución](../AGENTS.md#cómo-se-corre) para la suite
completa. Antes del merge, el [verificador de cierre](../.agents/skills/cerrar-fase/verificar_cierre.py)
identifica la fase por la rama actual. Ejecuta solo las pruebas de la fase si
la suite completa pasó en CI para el mismo commit del PR abierto hacia `main`
y la rama incluye la base vigente de ese PR. Sin evidencia verificable, ejecuta
la suite completa en paralelo con cuatro procesos.

Por defecto, el verificador solo informa el resultado. Usá `--marcar` para
incluir la casilla en el PR de fase después de aprobar los controles.
El cierre se hace efectivo al integrar el PR en `main`.

## Revisión del PR

- [ ] Cada criterio afectado tiene una prueba trazable con aserciones suficientes.
- [ ] Cada caso aporta cobertura distinta y las variantes adicionales están justificadas.
- [ ] Las pruebas usan datos mínimos y mantienen el aislamiento en paralelo.
- [ ] La evidencia corresponde al código vigente e indica qué se ejecutó, con cuántos procesos, el resultado, la duración y las excepciones a los objetivos.
