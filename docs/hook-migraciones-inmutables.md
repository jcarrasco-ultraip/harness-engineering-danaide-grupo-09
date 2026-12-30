# Hook de migraciones inmutables

La [constitución](../constitution.md#calidad) exige conservar las migraciones ya
integradas en `main`. El hook `.codex/hooks/migraciones_inmutables.py` aplica esa
regla antes de las operaciones de archivos del agente; no necesita PostgreSQL.

## Funcionamiento y cobertura

El adaptador de `.codex/hooks.json` recibe `PreToolUse` y extrae las rutas de
`apply_patch`, incluidos origen y destino de cada movimiento.

Los hooks del proyecto se ejecutan desde la raíz del repositorio. El script
reutiliza la extracción de rutas de `spec_primero`, normaliza rutas absolutas,
relativas y con `..`, y comprueba tanto la ruta escrita como su destino si hay
enlaces simbólicos. Para cada ruta bajo `migrations/versions/`:

1. Resuelve `origin/main^{commit}` una vez por operación.
2. Consulta únicamente esa ruta con `git ls-tree`, usando rutas literales y
   separación NUL para no confundir espacios con separadores.
3. Si existe en ese commit, responde `deny`; si la consulta fue exitosa y la ruta
   no existe, responde `allow`.

| Operación interceptada | Resultado |
|---|---|
| Escribir o editar `0001_initial_schema.py` o `0002_require_support_level.py`, si ya están en `origin/main` | `deny` |
| Eliminar una migración integrada | `deny` |
| Crear o editar una migración todavía ausente de `origin/main` | `allow` |
| Renombre representado como `apply_patch` con las rutas de origen/destino expuestas | `deny` si afecta una migración integrada |
| Operación con varias rutas, alguna protegida | `deny` para la operación completa |
| Editar `app/models.py`, documentación u otros archivos fuera del directorio | `allow`, sin consultar Git |

El mensaje de rechazo indica que se debe crear una nueva revisión. Una migración
nueva pasa a estar protegida cuando aparece en la referencia local `origin/main`.

## Fallos y limitaciones

El control falla cerrado: si falta la referencia, Git falla o agota su timeout,
se rechaza la operación sobre migraciones. Una entrada JSON inválida o un evento
sin rutas verificables también se rechaza porque no se puede determinar su alcance.
El control requiere que Codex ejecute correctamente el adaptador. Un archivo ajeno al directorio no depende de Git.

`origin/main` es local: actualizarla antes de trabajar, por ejemplo mediante
`git fetch origin main`. El hook no consulta la red ni garantiza que la referencia
esté actualizada. Tampoco conoce migraciones aplicadas en bases compartidas antes
de integrarse a `main`.

Solo cubre las rutas expuestas por los eventos `apply_patch`: no intercepta
comandos de terminal, scripts, editores manuales, otras herramientas, renombres
sin esas operaciones ni movimientos de directorios padre. No agrega mecanismos
para cubrir esas vías, ni un gate de CI. La corrección de nuevas migraciones sigue
dependiendo de las pruebas existentes y la revisión humana.

## Pruebas

Desde la raíz, con pytest disponible:

```sh
python -m pytest -q .codex/hooks/tests
```

Las pruebas usan repositorios Git temporales y una referencia `origin/main`
sintética; no cambian ramas, commits ni referencias del repositorio del equipo.
Cubren las operaciones de la tabla, normalización y enlaces, actualización de la
referencia, eventos inválidos, referencia ausente y fallos/timeout de Git. Comprueban
el protocolo JSON por stdin/stdout. No sustituyen una comprobación en el Execution
Log del cliente para confirmar qué herramientas emiten cada evento en su versión.
