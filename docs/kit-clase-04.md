# Kit de verificación y harness seguro (clase 4)

La rama `referencia/clase-04` trae los gates, la eval y los hooks, para adaptar al repo de cada grupo.
Lo que ejercita criterio no viene hecho: el hook propio del grupo y el checklist de harness seguro.

| Pieza | Archivo | Qué hace |
|---|---|---|
| Workflow de gates | `.github/workflows/gates.yml` | En cada PR y en cada push a `main`: trazabilidad, eval, secretos, tests y lint |
| Gate de trazabilidad | `gates/trazabilidad.py` | Una fase tachada en el backlog tiene un `test_r<n>_...` por criterio; si no, rojo |
| Eval de los specs | `evals/eval_spec.py` | Rúbrica de 0 a 100: ids, forma EARS, tamaño, secciones, sin stack. Umbral arriba del archivo |
| Hook `comandos` | `.codex/hooks/comandos.py` | Terminal: bloquea push a main, destinos ambiguos, push forzado, `--no-verify`, `rm -rf`, `curl \| sh` y archivos `.env` sensibles; la regla de Codex pide confirmación para el prefijo `git push` |
| Hook `contexto` | `.codex/hooks/contexto.py` | Intenta bloquear rutas sensibles explícitas en comandos y parches |
| Hook `spec_primero` | `.codex/hooks/spec_primero.py` | Requiere spec antes de editar código |
| Hook propio `migraciones_inmutables` | `.codex/hooks/migraciones_inmutables.py` | Bloquea escrituras y eliminaciones de migraciones presentes en `origin/main`; [alcance y pruebas](hook-migraciones-inmutables.md) |
| GitLab | `docs/gitlab-ci.md` | Los mismos gates en `.gitlab-ci.yml` y dónde corre cada uno en Gitflow |
| Checklist | `docs/checklist-harness-seguro.md` | Los controles del grupo y sus referencias para el TFI |

`.codex/hooks.json` incluye los tres hooks del kit y el hook propio de migraciones. En un proyecto de confianza, revisá y habilitá los hooks de Codex. Desde la raíz, usá Python 3 disponible como `python3`.
El adaptador controla comandos Bash y rutas de parches. La regla de confirmación cubre el prefijo `git push`.
Los hooks solo cubren los eventos que interceptan.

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

## Probar el harness en la máquina

Instalá la dependencia de CommonMark en el entorno Python que usa el harness.
Para ejecutar las pruebas del harness, instalá también pytest.

```bash
python -m pip install -r requirements-harness.txt pytest==9.2.0
python -m pytest -q .agents/skills/cerrar-fase/tests .codex/hooks/tests gates/tests evals/tests
python evals/eval_spec.py
python gates/trazabilidad.py
```
