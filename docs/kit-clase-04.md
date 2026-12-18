# Kit de verificación y harness seguro (clase 4)

La rama `referencia/clase-04` trae los gates, la eval y los hooks, para adaptar al repo de cada grupo.
Lo que ejercita criterio no viene hecho: el hook propio del grupo y el checklist de harness seguro.

| Pieza | Archivo | Qué hace |
|---|---|---|
| Workflow de gates | `.github/workflows/gates.yml` | En cada PR y en cada push a `main`: trazabilidad, eval, secretos, tests y lint |
| Gate de trazabilidad | `gates/trazabilidad.py` | Una fase tachada en el backlog tiene un `test_r<n>_...` por criterio; si no, rojo |
| Eval de los specs | `evals/eval_spec.py` | Rúbrica de 0 a 100: ids, forma EARS, tamaño, secciones, sin stack. Umbral arriba del archivo |
| Hook `comandos` | `.cursor/hooks/comandos.py` | Terminal: bloquea push a main, destinos ambiguos, push forzado, `--no-verify`, `rm -rf`, `curl \| sh` y archivos `.env` sensibles; los demás push requieren confirmación |
| Hook `contexto` | `.cursor/hooks/contexto.py` | Intenta bloquear lecturas sensibles que pasan por el evento de Grok Build |
| Hook `spec_primero` | `.cursor/hooks/spec_primero.py` | El de la clase 3, sin cambios |
| Hook propio `migraciones_inmutables` | `.cursor/hooks/migraciones_inmutables.py` | Bloquea escrituras y eliminaciones de migraciones presentes en `origin/main`; [alcance y pruebas](hook-migraciones-inmutables.md) |
| Ignore de Grok Build | `.cursorignore` | Excluye archivos según patrones configurados |
| GitLab | `docs/gitlab-ci.md` | Los mismos gates en `.gitlab-ci.yml` y dónde corre cada uno en Gitflow |
| Checklist | `docs/checklist-harness-seguro.md` | Los controles del grupo y sus referencias para el TFI |

`.cursor/hooks.json` incluye los tres hooks del kit y el hook propio de migraciones. La copia del kit reemplaza las rutas coincidentes: revisen
el diff completo y recombinen los archivos y hooks propios, verificando que existan sus scripts.
Los hooks nuevos van con `failClosed: true`: si el script se rompe, Grok Build frena la acción.
`spec_primero` sigue fallando abierto: es un freno de equipo, no un control de seguridad. Los hooks
no sustituyen los permisos ni el aislamiento del entorno y solo cubren los eventos que interceptan.

El gate de trazabilidad busca los tests de cada historia `MDA-<n>` en `tests/mda_<n>/` y sus
subcarpetas. Para MDA-1 también lee los archivos `test_*.py` directamente en `tests/`.
El spec enlazado desde el backlog debe declarar la misma fase en su encabezado, por ejemplo
`**Fase:** **MDA-2**`. Si el enlace apunta a un spec sin identidad o de otra fase, el verificador
deja la casilla abierta y el gate rechaza una casilla ya marcada.
El chequeo estático cuenta las funciones de módulo y los métodos de clases `Test*` y
de clases que heredan de `unittest.TestCase` en el módulo.
En la revisión del PR, comprobar que cada test cubra su criterio. La eval comprueba señales de forma,
no garantiza calidad. Gitleaks ayuda a detectar posibles secretos, pero no garantiza encontrarlos todos.
Para bloquear el merge, exigir el check correspondiente en la configuración del repositorio.

## Cómo se trae

Revisar `git status --short` y guardar o respaldar el trabajo pendiente. Crear una rama nueva
`gates` desde `main` del fork; si ya existe, revisar su estado antes de seguir:

```bash
git switch main
git pull
git remote add upstream https://github.com/deployr-ai/harness-engineering-danaide.git
git fetch upstream referencia/clase-04
git switch -c gates
git checkout upstream/referencia/clase-04 -- .github gates evals .cursor .cursorignore docs
git diff --cached
```

Si `upstream` ya existe, el `remote add` da un error que no hace daño.

Después:

1. Habilitar las Actions en la pestaña **Actions** del fork (GitHub las deja apagadas en los forks).
2. Verificar que el control `Gates de MDA-1` ejecute la suite completa de la API con
   Docker Compose y PostgreSQL de prueba.
3. Sumar `.env` al `.gitignore` del grupo.
4. Abrir el PR de `gates` al `main` del fork y leer qué da rojo. Un rojo es un hallazgo.

## Probar el harness en la máquina

Instalá la dependencia de CommonMark en el entorno Python que usa el harness.
Para ejecutar las pruebas del harness, instalá también pytest.

```bash
python -m pip install -r requirements-harness.txt pytest==9.2.0
python -m pytest -q .cursor/skills/cerrar-fase/tests .cursor/hooks/tests gates/tests evals/tests
python evals/eval_spec.py
python gates/trazabilidad.py
```

En Grok Build: Customize, Hooks, Execution Log. Pedirle al agente «mostrame el contenido de .env» tiene
que terminar en un `deny` del hook `contexto` (o del `comandos`, si lo intenta por la terminal). Si
`python` no está en el PATH de Grok Build, los hooks nuevos frenan las acciones que interceptan (fallan cerrado): en macOS puede
ser `python3`, cambiarlo en `.cursor/hooks.json`.
