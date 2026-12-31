# Mesa de Ayuda

Una API para gestionar tickets de soporte con SLA y escalamiento. Este repo arranca vacío: lo
construimos entre todos, de a una fase por vez, trabajando con un agente de código.

## Input de los stakeholders

- Lucía, de ingeniería, quiere un servicio confiable sobre un stack popular y fácil de mantener:
  Python con FastAPI, PostgreSQL como base de datos, pruebas con pytest y todo corriendo con Docker
  Compose.
- Martín, de producto, tiene un conjunto de funcionalidades sobre tickets: crearlos (cliente,
  categoría, prioridad, descripción), asignarlos, responderlos, escalarlos de nivel (1, 2 y 3) y
  cerrarlos. Cada prioridad tiene un SLA de primera respuesta y de resolución; cuando un SLA se
  vence, el ticket se marca y se escala.
- Sofía, de operaciones, quiere ver cómo viene el trabajo: tickets abiertos por nivel y
  cumplimiento de SLA.

## Historias cargadas en Jira

Martín ya cargó estas historias. Las claves son las de Jira; el número no es el orden de trabajo.

- **MDA-1** Crear y consultar tickets.
- **MDA-2** Asignar y responder tickets.
- **MDA-3** Cerrar tickets.
- **MDA-4** SLA por prioridad: vencimientos de primera respuesta y de resolución.
- **MDA-5** Escalar de nivel (1, 2 y 3).
- **MDA-6** SLA vencido: marcar el ticket y escalarlo.
- **MDA-7** Reportes para operaciones: abiertos por nivel y cumplimiento de SLA.

## Historias definidas en el repositorio

Las claves MDA-8 y MDA-9 identifican las historias que el grupo separó para
registrar las fechas necesarias para el SLA.

### MDA-8 — Primera respuesta al cliente

Como agente de soporte, quiero registrar la primera respuesta visible para el
cliente y su fecha en un ticket existente, incluso si sigue sin asignar, para que
el SLA pueda medir el tiempo de primera respuesta. Esta historia precede al resto
del flujo de asignación y respuestas de MDA-2.

### MDA-9 — Cierre básico para el SLA de resolución

Como agente de soporte, quiero cerrar un ticket abierto y registrar su fecha de
cierre para que el SLA pueda medir el tiempo de resolución. Esta historia precede
a las reglas adicionales de cierre de MDA-3.

## Cómo arranca cada grupo

Cada grupo trabaja en su propio fork de este repo. Este repo queda con el punto de partida y para
las demos de clase.

1. Un integrante hace el fork con el nombre `harness-engineering-danaide-grupo-NN` (por ejemplo,
   `harness-engineering-danaide-grupo-03`, con el número del Sheet de grupos) y suma al resto del
   grupo como colaboradores (Settings, Collaborators).
2. Cada integrante clona el fork: `git clone https://github.com/<usuario>/harness-engineering-danaide-grupo-NN.git`.
3. Una rama de integración por fase, con la clave de la historia en el nombre: `git switch -c MDA-1-tickets`.
4. El PR de fase va al `main` **del fork**. Al abrirlo, GitHub propone como destino este repo: cambiar
   "base repository" por el fork del grupo.
5. Otro integrante revisa el PR y el grupo lo mergea. Ese merge cierra la fase.
6. El link del fork va en la columna **Fork (GitHub)** del Sheet de grupos.

Para los gates en CI, habilitar las Actions en la pestaña **Actions** del fork: GitHub las deja
apagadas en los forks. Si este README cambia después de hacer el fork, el botón **Sync fork** trae
los cambios.

## Cómo trabajamos

- `constitution.md`: los acuerdos del proyecto. Cambian poco y con acuerdo del equipo.
- `specs/backlog.md`: el orden de los temas. Fases chicas, en orden de implementación, cada una con
  su historia `MDA-n`. El orden y el tamaño de las fases los decide el equipo. Se revisa entre fase
  y fase.
- `specs/NNN-<tema>/spec.md`: el spec de cada fase, antes de escribir código.

Todos los datos del proyecto son sintéticos: no uses datos reales de personas ni de sistemas.

## Desarrollo local

El entorno local requiere Docker con Docker Compose. Los valores de usuario y
contraseña del Compose son datos sintéticos de desarrollo; no los uses fuera de
este entorno.

```sh
docker compose up --build
```

Si ya levantaste el entorno con `--project-name mesa-ayuda-dev`, seguí usando
ese parámetro en los comandos de desarrollo para acceder a su volumen existente.

El arranque espera a PostgreSQL, aplica las migraciones pendientes y luego inicia
la API y el servicio `sla-worker`. Para aplicar las migraciones manualmente:

```sh
docker compose run --rm migrate
```

El verificador busca incumplimientos al arrancar y vuelve a buscar cada 20
segundos desde el inicio de la última selección exitosa. Reintenta los fallos
de selección y, al recuperar la conexión o reiniciar, busca todos los
incumplimientos que todavía estén sin marcar. Si falla la confirmación de un
ticket, reintenta ese ticket en el mismo ciclo. Cada intento de aplicación
lee las marcas bajo bloqueo para evitar duplicar un ascenso.

`docker compose logs sla-worker` muestra los conteos por SLA, la duración de
la detección y el tiempo hasta confirmar los cambios. También registra
demoras y ciclos interrumpidos. Al reconectar, la duración informada toma
como referencia el inicio del último intento que encontró la conexión
indisponible. La prueba con reloj controlado mide desde el momento en que
vuelve a estar disponible.

Para ejecutar un solo ciclo en la base de pruebas y salir al confirmar sus
resultados:

```sh
docker compose --project-name mesa-ayuda-test --profile test run --rm test sh -c \
  'alembic upgrade head && python -m app.sla_worker --once'
docker compose --project-name mesa-ayuda-test --profile test down
```

La carga de datos sintéticos es explícita y no se ejecuta automáticamente. Definí
en el entorno local valores sintéticos para `MDA_SEED_PASSWORD_CLIENT_10001`,
`MDA_SEED_PASSWORD_CLIENT_10002`, `MDA_SEED_PASSWORD_SUPPORT` y
`MDA_SEED_PASSWORD_OPERATIONS`, y pasalos al servicio al ejecutar:

```sh
docker compose run --rm \
  -e MDA_SEED_PASSWORD_CLIENT_10001 \
  -e MDA_SEED_PASSWORD_CLIENT_10002 \
  -e MDA_SEED_PASSWORD_SUPPORT \
  -e MDA_SEED_PASSWORD_OPERATIONS \
  api python -m app.seed
```

El comando crea los clientes, identidades y categorías sintéticos; almacena las
contraseñas con Argon2id. No guardes los valores de las variables en el repositorio.

`POST /auth/login` recibe `username` y `password`. Si las credenciales son
válidas, devuelve `access_token`, `token_type: "Bearer"` y `expires_in` en
segundos. La duración predeterminada es 3600 segundos y se puede configurar con
`MDA_SESSION_TTL_SECONDS`. La API valida al arrancar que el valor sea un entero
positivo en segundos y que permita calcular una fecha de vencimiento. Las
credenciales inválidas responden con HTTP 401 y el mismo error genérico para un
username inexistente o un password incorrecto.

`POST /tickets` requiere seis campos. Por ejemplo, para crear un ticket
con una sesión autorizada, enviá este cuerpo con datos sintéticos.

```json
{
  "client_id": 10001,
  "category": "Accesos",
  "priority": "Alta",
  "description": "Solicitud sintética de acceso",
  "reporter_name": "Persona sintética",
  "reporter_contact": "Interno 101"
}
```

El nombre y el contacto son textos obligatorios que deben contener al menos
un carácter distinto de espacio en blanco. El contacto admite texto libre.
El alta y el listado omiten ambos campos. El cierre los elimina del ticket
sin cambiar el identificador del cliente ni el contenido de los mensajes.

`GET /tickets/{id}` requiere `Authorization: Bearer <access_token>`. Devuelve
HTTP 200 con los campos de la respuesta de alta, el acuse, la primera respuesta,
la fecha de cierre y el objeto `sla`. Cada cliente puede consultar sus
tickets y soporte puede consultar los de cualquier cliente. Un ticket ajeno
para el cliente y un ticket inexistente devuelven el mismo cuerpo HTTP 404,
`{"detail":{"code":"ticket_not_found"}}`. Con una sesión autorizada, un `id`
que no sea un entero decimal positivo entre 1 y 9223372036854775807 devuelve
HTTP 422 e identifica el parámetro de ruta `id`.

Solo el detalle autorizado muestra `reporter_name` y `reporter_contact`.
Un ticket abierto muestra los valores registrados. Después del cierre las dos
claves siguen presentes con valor `null`. La descripción y las respuestas se
conservan, por lo que conviene usar los campos específicos para el contacto.

El detalle incluye los vencimientos originales en UTC y el estado de cada
SLA al consultar el ticket (`pendiente`, `cumplido` o `incumplido`).
El siguiente fragmento corresponde a un ticket de prioridad Alta creado
el viernes a las 22:00 UTC y cerrado media hora después sin respuesta.

```json
{
  "first_response": null,
  "sla": {
    "first_response": {"due_at": "2026-12-25T23:00:00Z", "status": "incumplido"},
    "resolution": {"due_at": "2026-12-26T06:00:00Z", "status": "cumplido"}
  }
}
```

El detalle y cada fila de `GET /tickets` incluyen las marcas booleanas
`first_response_breach_marked` y `resolution_breach_marked`. El campo
`sla` del detalle indica el cumplimiento calculado en el momento de la consulta.
Un SLA vencido puede figurar como `incumplido` con la marca en `false` hasta
que el verificador registre el incumplimiento.

Con el token de inicio de sesión en `ACCESS_TOKEN`, podés listar tickets
sin la marca de primera respuesta o combinar ambas marcas con una categoría.

```sh
curl --get http://localhost:8000/tickets \
  --header "Authorization: Bearer $ACCESS_TOKEN" \
  --data-urlencode 'first_response_breach_marked=false'

curl --get http://localhost:8000/tickets \
  --header "Authorization: Bearer $ACCESS_TOKEN" \
  --data-urlencode 'first_response_breach_marked=true' \
  --data-urlencode 'resolution_breach_marked=true' \
  --data-urlencode 'category=Accesos'
```

Cada filtro de marca admite una sola aparición con el texto exacto `true`
o `false`. Omitirlo admite ambos valores. Las filas y el total cumplen todos
los filtros enviados y el alcance de la sesión. Cada cliente ve sus propios
tickets y soporte puede consultar los de todos los clientes.

La API queda disponible en `http://localhost:8000`. `/health/live` verifica que
la aplicación responde y `/health/ready` verifica también la conexión a
PostgreSQL.

Los errores inesperados de solicitudes devuelven HTTP 500 con
`{"detail":{"code":"internal_error"}}`, sin detalles de la excepción. Los
fallos de transacción al crear un ticket conservan el código
`ticket_creation_failed`. OpenAPI documenta ambos casos.

Los accesos se registran con método, ruta de plantilla y estado, por ejemplo
`HTTP GET /tickets/{id} 200`. Se reemplaza el access log predeterminado de
Uvicorn para omitir los valores de ruta, la query, las cabeceras y los cuerpos.
Las rutas no reconocidas y los métodos no reconocidos usan marcadores fijos
en el registro. Los errores inesperados se registran con un mensaje fijo, sin
incorporar el detalle de la excepción ni sus valores.

Cuando se habilitan logs SQL de INFO, los parámetros de las consultas de la
API permanecen ocultos. Los registros DEBUG del motor SQL se descartan para
evitar que incluyan filas con hashes de credenciales o descripciones.

## Verificación de MDA-1

Los PR con destino a `MDA-1-tickets` o `main` del fork ejecutan el check
**Gates de MDA-1**. La comprobación local requiere Python 3 y Docker Compose.
Ejecutá el siguiente bloque desde la raíz del repo.

```sh
(
  set -e
  export COMPOSE_PROJECT_NAME=mesa-ayuda-test
  python3 scripts/check_mda1_traceability.py
  docker compose --profile test down
  trap '
    result=$?
    docker compose --profile test down || {
      cleanup_result=$?
      [ "$result" -ne 0 ] || result=$cleanup_result
    }
    exit "$result"
  ' EXIT
  docker compose --profile test config --quiet
  docker compose --profile test run --build --rm test
)
```

El proyecto `mesa-ayuda-test` usa una base temporal propia. El primer `down`
descarta la base temporal de una ejecución previa. El bloque retira los
servicios al terminar y conserva el código de salida de un paso que falló.
Para correr en paralelo, cambiá `COMPOSE_PROJECT_NAME` dentro del bloque.

La suite ejecuta las pruebas unitarias, HTTP y de PostgreSQL. Aplica las
migraciones Alembic sobre una base vacía, verifica que dos ejecuciones de
`python -m app.seed` conserven las filas precargadas y prueba la persistencia de
un ticket y de su sesión Bearer con dos procesos Uvicorn consecutivos sobre la
misma base. Para ejecutar solo la prueba de reinicio, reemplazá el paso `run`
del bloque anterior por el siguiente comando.

```sh
docker compose --profile test run --build --rm test pytest -q tests/test_ticket_restart.py
```

La suite verifica OpenAPI para creación, detalle y listado, incluidos los
esquemas de autenticación, los errores, los filtros y la paginación. Con la
API de desarrollo en ejecución, el contrato se puede consultar en
`http://localhost:8000/docs` y `http://localhost:8000/openapi.json`.

Para revisar el PR, contrastá la [matriz R1–R31](specs/001-tickets/tasks.md#cobertura-de-aceptación)
con las pruebas y los criterios del [spec](specs/001-tickets/spec.md). El
comando de trazabilidad comprueba los identificadores declarados en el spec y
sus referencias en los nombres de pruebas. Revisá también el contrato OpenAPI,
la evidencia roja y verde y las pruebas de confidencialidad en errores y logs.
El PR de fase a `main` requiere la revisión de otro integrante y CI aprobada.
El merge habilita el cierre de MDA-1 en el backlog.
