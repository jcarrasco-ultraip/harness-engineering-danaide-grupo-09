# Plan de MDA-7 — Tickets abiertos por nivel

[Spec aprobado](spec.md) · [Tareas](tasks.md) · [Historia](../backlog.md#después-de-mda-10--reportes-para-operaciones)

## Base de integración

El [PR de fase #59](https://github.com/jcarrasco-ultraip/harness-engineering-danaide-grupo-09/pull/59)
apunta a `main`. La rama conserva su origen en `replanning-post-mda-10`
(`#57`, `e0782fa`). Esa dependencia sigue pendiente de integración.
La rama de fase incorpora `MDA-10-consulta-incumplimientos` en `3becb31`,
incluido el `main` vigente en `765cc41`. Esta sincronización actualiza la
base técnica; las tareas de MDA-10 y el replanning siguen pendientes de
integración. Las siguientes sincronizaciones respetarán este orden:

1. Integrar T01, T02 y T03 de MDA-10 (#55 → #56 → #58), verificar el
   cierre e integrar la fase mediante #54. MDA-6 y la división inicial
   del backlog ya están integradas en `main`.
2. Sincronizar #57 con el `main` que incluya MDA-10, cambiar su destino
   a `main` e integrar la reorganización del backlog una vez revisada.
3. Integrar las tareas de MDA-7 en `MDA-7-reportes-abiertos` en orden
   T01 (#60) → T02 (#61), conservando la ascendencia con merge commits.
   T02 contiene el commit `d578071` de T01 y un commit propio.
4. Sincronizar MDA-7 con el `main` resultante y confirmar que el diff de
   #59 contiene solo cambios de MDA-7. Revalidar sobre esa base, verificar
   el cierre e incluir la casilla marcada antes del merge de #59.

T01 cubre R1–R5. T02 cubre R6–R7 y la regresión integrada, incluido el
worker real. Ambas tareas tienen implementación y CI aprobada en sus PRs.
La validación de cierre corresponde al conjunto integrado sobre su base definitiva.

## Contrato HTTP y permisos (R1–R5)

Registrar en [app/main.py](../../app/main.py) un router en `app/reports.py`
con `GET /reports/open-tickets-by-level`. La respuesta 200 es un arreglo
JSON de tres objetos en orden ascendente de nivel. Cada objeto contiene
`level` (entero de 1 a 3) y `count` (entero no negativo).

```json
[
  {"level": 1, "count": 7},
  {"level": 2, "count": 0},
  {"level": 3, "count": 2}
]
```

Reutilizar la resolución de la sesión Bearer separándola del control de
rol de [app/tickets.py](../../app/tickets.py). Mantener el esquema Bearer
`TicketBearer` publicado y la autorización actual de las rutas de tickets.
El reporte exige el rol persistido `operations` y evalúa la solicitud en
este orden.

1. Ante credenciales ausentes, malformadas, desconocidas o vencidas,
   responder 401 con `WWW-Authenticate: Bearer` y
   `{"detail":{"code":"authentication_required"}}`.
2. Ante una sesión vigente de cliente o soporte, responder 403 con
   `{"detail":{"code":"forbidden"}}`.
3. Con una sesión de operaciones, si `Request.query_params` contiene algún
   parámetro, responder 422 mediante el manejador de validación existente.
   Usar un único error `extra_forbidden` con ubicación `["query"]` y texto
   fijo para omitir nombres y valores enviados. Cubrir entradas vacías y
   repetidas, además de filtros conocidos de tickets como `client_id`.
4. Ejecutar el agregado después de completar las comprobaciones anteriores.

Documentar en OpenAPI el esquema Bearer, los estados 200, 401, 403 y 422,
la cabecera de 401 y el arreglo de tres pares. La respuesta 200 incluye
`Cache-Control: no-store` para evitar conservar el recuento autenticado.
La ruta se publica sin parámetros de consulta.

## Lectura agregada y consistencia (R4–R7)

Usar el modelo `Ticket` existente. Ejecutar una sola sentencia de SQLAlchemy
equivalente a `SELECT level, COUNT(*) FROM tickets WHERE status = 'abierto' GROUP BY level`.
Completar las cantidades ausentes con cero y ordenar en la aplicación.
El agregado consulta a todos los clientes y cuenta cada fila abierta en el
nivel vigente. La primera respuesta, la asignación y las marcas de SLA
son independientes de la condición de apertura.

Usar una transacción de solo lectura con `READ COMMITTED`. PostgreSQL
mantiene una única vista de los datos confirmados al inicio de esa sentencia
para todos los grupos. Las operaciones concurrentes pueden confirmarse
mientras se prepara la respuesta y sus efectos serán visibles a partir de
un nuevo agregado. La consulta usa el esquema y las migraciones existentes
y prescinde de bloqueos de fila. El verificador de SLA sigue ejecutándose
por su cuenta.

## Validación

- En T01, reutilizar las fixtures de autenticación y PostgreSQL de
  [tests/conftest.py](../../tests/conftest.py). Probar 401 y 403 con y sin
  parámetros, 422 para operaciones y el contrato exacto del 200 sobre una
  base vacía y otra con tickets de varios clientes. Combinar niveles,
  tickets cerrados, primeras respuestas y marcas persistidas. Verificar
  el OpenAPI y correr la regresión de autenticación y acceso a tickets.
- En T02, probar R6 con dos conexiones sobre PostgreSQL. Reutilizar el
  patrón de [tests/test_ticket_pagination.py](../../tests/test_ticket_pagination.py)
  y observar con un evento SQLAlchemy de la clase `Engine` la lectura de
  tickets en la conexión de la API. Tras ejecutar su primera sentencia de
  lectura, antes de que la ruta responda, confirmar en otra conexión una
  transacción que cree, escale y cierre tickets sintéticos. Elegir datos
  donde cambien los tres recuentos, comprobar que el GET en curso devuelve
  el vector anterior completo y que el siguiente devuelve el posterior.
  Retirar el evento al terminar la prueba y usar sincronización explícita.
- Para R7, preparar un ticket abierto con plazos vencidos y marcas aún
  pendientes. Sin verificador en ejecución, comparar todas las columnas
  de los tickets desde una conexión independiente antes y después de
  cada caso 200, 401, 403 y 422. Verificar que las solicitudes rechazadas
  terminan antes de ejecutar el agregado.
- Completar el recorrido con el alta, la primera respuesta, el
  escalamiento manual, un ciclo real de `python -m app.sla_worker --once`
  y el cierre. Comprobar el reparto después de cada operación confirmada.
  Reutilizar el patrón de CLI de [MDA-6](../../tests/mda_6/test_worker.py)
  y reservar un ticket vencido independiente para observar el ascenso
  automático.

Ubicar las pruebas de aceptación en `tests/mda_7/` con nombres
`test_r<n>_<comportamiento>`. Registrar el fallo esperado, la ejecución exitosa
y la regresión afectada. Si una prueba nueva de T02 pasa porque T01 ya
satisface el criterio, demostrar que detecta el defecto con una variante
local descartable, como leer los niveles en sentencias separadas para R6
o confirmar una escritura sintética desde otra conexión durante el GET
para R7, manteniendo el estado HTTP esperado.

Seguir [AGENTS.md](../../AGENTS.md) para la suite completa en PostgreSQL
aislado, Compose y Ruff. Correr también la trazabilidad y la evaluación de
specs de [CI](../../.github/workflows/gates.yml). Adjuntar al PR de fase
los resultados y la cobertura de R1–R7 sobre la base definitiva.
