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

## Cómo arranca cada grupo

Cada grupo trabaja en su propio fork de este repo. Este repo queda con el punto de partida y para
las demos de clase.

1. Un integrante hace el fork con el nombre `harness-engineering-danaide-grupo-NN` (por ejemplo,
   `harness-engineering-danaide-grupo-03`, con el número del Sheet de grupos) y suma al resto del
   grupo como colaboradores (Settings, Collaborators).
2. Cada integrante clona el fork: `git clone https://github.com/<usuario>/harness-engineering-danaide-grupo-NN.git`.
3. Una rama por fase, con la clave de la historia en el nombre: `git switch -c MDA-1-tickets`.
4. El PR va al `main` **del fork**. Al abrirlo, GitHub propone como destino este repo: cambiar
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
la API. Para aplicar las migraciones manualmente:

```sh
docker compose run --rm migrate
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

`GET /tickets/{id}` requiere `Authorization: Bearer <access_token>`. Devuelve
HTTP 200 con los mismos campos que `POST /tickets`. Cada cliente puede consultar
sus tickets y soporte puede consultar los de cualquier cliente. Un ticket ajeno
para el cliente y un ticket inexistente devuelven el mismo cuerpo HTTP 404,
`{"detail":{"code":"ticket_not_found"}}`. Con una sesión autorizada, un `id`
que no sea un entero decimal positivo entre 1 y 9223372036854775807 devuelve
HTTP 422 e identifica el parámetro de ruta `id`.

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

Para construir la imagen de pruebas y ejecutar la suite contra una base
PostgreSQL aislada:

```sh
docker compose --project-name mesa-ayuda-test --profile test down
docker compose --project-name mesa-ayuda-test --profile test build test
docker compose --project-name mesa-ayuda-test --profile test run --rm test
docker compose --project-name mesa-ayuda-test --profile test down
```

El proyecto `mesa-ayuda-test` usa una base temporal propia. Los comandos `down`
de este bloque detienen los servicios de ese proyecto.

La suite verifica la persistencia tras un reinicio real de la API. Ejecuta dos
procesos Uvicorn consecutivos dentro del contenedor de pruebas, sobre la misma
base PostgreSQL. Para ejecutar solo esta verificación, reemplazá el paso `run`
del bloque anterior por este comando.

```sh
docker compose --project-name mesa-ayuda-test --profile test run --rm test pytest -q tests/test_ticket_restart.py
```
