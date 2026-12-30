# AGENTS.md

## Qué es

Mesa de Ayuda es una API FastAPI con PostgreSQL para gestionar tickets de soporte. [Constitución del proyecto](constitution.md).

## Dónde está cada cosa

Ubicá la carpeta de la fase en [`specs/backlog.md`](specs/backlog.md).

| Ruta | Qué es | Cuándo leerla |
| --- | --- | --- |
| [`README.md`](README.md) | Historias MDA, entorno local y carga de datos sintéticos | Al ubicar una historia o preparar el entorno |
| [`specs/backlog.md`](specs/backlog.md) | Orden y estado de las fases | Al empezar o cerrar una fase |
| `specs/NNN-<tema>/spec.md` | Alcance y criterios de aceptación `R<n>` | Antes de planificar, programar o revisar la fase |
| `specs/NNN-<tema>/plan.md` | Decisiones técnicas y estrategia de validación | Antes de diseñar o implementar un cambio |
| `specs/NNN-<tema>/tasks.md` | Tareas `Tnn`, dependencias y evidencia | Al elegir, implementar o dar por terminada una tarea |
| [`app/main.py`](app/main.py), [`app/auth.py`](app/auth.py) | Rutas, validación HTTP, sesiones y permisos | Al tocar la API o el acceso a tickets |
| [`app/models.py`](app/models.py), [`app/database.py`](app/database.py), [`migrations/`](migrations/) | Modelos SQLAlchemy, conexión y migraciones Alembic | Al cambiar persistencia o esquema |
| [`app/seed.py`](app/seed.py) | Carga explícita de identidades, clientes y categorías sintéticos | Al preparar datos locales o revisar la carga inicial |
| [`docs/testing.md`](docs/testing.md) | Normas de cobertura, aislamiento y tiempos de ejecución | Lectura obligatoria antes de escribir, modificar o revisar pruebas |
| [`tests/`](tests/), [`pytest.ini`](pytest.ini) | Suite pytest y fixtures de PostgreSQL | Antes de escribir o ejecutar una prueba |
| [`compose.yaml`](compose.yaml), [`Dockerfile`](Dockerfile), `requirements*.txt` | Servicios, imágenes y dependencias fijadas | Al cambiar el entorno de desarrollo o de tests |
| [`.agents/skills/`](.agents/skills/), [`.codex/`](.codex/), [`docs/mcp-github.md`](docs/mcp-github.md) | Automatización del flujo y acceso a historias por MCP | Al usar el harness de Codex o configurar GitHub Issues |

## Cómo se corre

Desde la raíz, con Docker y Docker Compose.

**Tests**

```sh
docker compose --project-name mesa-ayuda-test --profile test down
docker compose --project-name mesa-ayuda-test --profile test build test
docker compose --project-name mesa-ayuda-test --profile test run --rm test
docker compose --project-name mesa-ayuda-test --profile test down
```

**Lint.** Con Ruff instalado desde `requirements-dev.txt`, corré `ruff check --target-version py312 app tests migrations`. Para validar Compose, corré `docker compose config --quiet`.

**App**

```sh
docker compose --project-name mesa-ayuda-dev up --build
```

La API queda en `http://localhost:8000`. Para cargar los datos sintéticos, seguí [Desarrollo local](README.md#desarrollo-local).

En Windows, preferí PowerShell 7 (`pwsh`). Si falta, usá comandos simples sin `&&` ni `||`.

## Cómo trabajamos

1. Tomá la primera fase pendiente del backlog. Creá una rama `MDA-n-<tema>` desde el `main` del fork y acordá el spec antes de implementar.
2. Hacé un commit por tarea con el formato `MDA-n Tnn: <descripción del cambio>`.
3. Seguí las [normas de pruebas](docs/testing.md). Escribí el test, verificá el fallo esperado, implementá y volvé a correr el test y la regresión afectada.
4. Consultá las dependencias en `tasks.md` para elegir la base de la rama de tarea. Enlazá el spec y adjuntá la evidencia en el PR. Seguí la [forma de trabajo](constitution.md#forma-de-trabajo) para el destino, la revisión y el orden de integración.

Para los PRs, pasá `--repo <fork>` a los comandos `gh pr` y usá el fork de `origin`.
Si falla el acceso, verificá la conexión y la sesión con `gh auth status --hostname github.com`.

### Mantenimiento de `tasks.md`

Usá `tasks.md` para mostrar el trabajo y el estado actual de la fase.

- Conservá las tareas, dependencias, criterios de aceptación y casillas de cumplimiento.
- Resumí la evidencia de cada tarea en un único párrafo de hasta 5 líneas.
  Incluí el fallo esperado cuando corresponda, la validación final y el enlace al PR.
- Al repetir una validación, reemplazá el resultado anterior por el vigente.
  Evitá acumular un historial de ejecuciones.
- Documentá en el PR los detalles de ejecución, fallos intermedios, reintentos,
  conflictos de merge y justificaciones técnicas.
- Registrá las decisiones de diseño en `plan.md`.

Mantené el documento conciso en cada actualización.

## Qué no se toca

- La constitución y el orden o tamaño de las fases requieren acuerdo del equipo.
- Incluí la casilla marcada en el PR de fase. El cierre se hace efectivo al integrar en `main`. El [verificador de cierre](.agents/skills/cerrar-fase/verificar_cierre.py) solo escribe con `--marcar` después de verificar la fase.
- Mantené los cambios dentro del alcance del spec de la fase y usá la base aislada para los tests.
- Usá solo datos sintéticos y mantené los secretos fuera del repo. [Seguridad y datos](constitution.md#seguridad-y-datos).
