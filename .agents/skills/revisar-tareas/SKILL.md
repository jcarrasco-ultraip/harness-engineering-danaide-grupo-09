---
name: revisar-tareas
description: Revisá una tarea, las tareas de una fase o la fase completa contra el spec y la constitución. Integrá PRs de tarea por dependencias cuando el equipo lo pida.
---

# Revisar tareas

Durante la revisión no edites archivos ni hagas commits. Si solo piden revisar,
devolvé los hallazgos sin mergear.

1. **Fase.** Identificá la fase por el PR, la clave `MDA-n` indicada o la rama
   actual. Confirmá la rama de integración y su único PR en el fork de `origin`.
   Si hay ambigüedad, pedí la referencia exacta. Leé `constitution.md`, el spec,
   el plan y las tareas de esa fase en su rama.
2. **Selección.** Consultá `gh pr list --repo <fork> --base <rama-de-fase> --state all --limit 1000`
   y cruzá cada `Tnn` de `tasks.md` con su PR. Solo `MERGED` cuenta como integrada.
   Buscá las tareas ausentes en el resto del fork para detectar otra base.
   Bloqueá las tareas con PR faltante o ambiguo, otra base o dependencias pendientes.
   Respetá la selección del pedido. Revisá de a una o en paralelo las tareas
   independientes con sus dependencias integradas.
3. **Revisión.** Compará `git diff <base>...<rama>` con las referencias actualizadas.
   En una tarea revisá contra la rama de fase solo su entrega, los criterios
   asignados y la evidencia de fallo, éxito y regresión. Si solo se prepara el
   spec, verificá alcance, preguntas abiertas y criterios testeables con una
   obligación EARS cada uno. Con más de 12 criterios, proponé dividir la fase.
   Comprobá que la evidencia de las tareas revisadas cumpla la
   [regla de mantenimiento de `tasks.md`](../../../AGENTS.md#mantenimiento-de-tasksmd).
   Si hay implementación, leé los tests `test_r<n>_...` y comprobá qué verifican.
   Señalá desvíos de alcance, versiones dudosas, secretos, datos reales y logs sensibles.
4. **Integración autorizada.** Mergeá de a un PR de tarea hacia la rama de fase.
   Antes de cada merge confirmá destino, SHA revisado, dependencias integradas,
   ausencia de bloqueos, CI aprobada y aprobación vigente de otro integrante.
   La revisión de Codex no sustituye esa aprobación. Usá `--match-head-commit <SHA>`
   con `gh pr merge`. Si una tarea pendiente parte de la rama que vas a integrar,
   usá merge commit para conservar la ascendencia. Si la dependencia ya entró por
   squash o rebase, reaplicá solo los commits propios de la tarea sobre la fase
   actualizada antes de volver a revisarla. Tras cada merge actualizá la base y
   revalidá los diffs, los checks y las aprobaciones pendientes.
5. **Fase completa.** Cuando lo pida el equipo o `cerrar-fase`, comprobá que todas
   las tareas estén integradas y que el PR de fase apunte a `main` del fork.
   Revisá el diff completo contra `main`, las interacciones entre tareas y la
   cobertura de todos los criterios del spec. No mergees el PR de fase.

Informá por PR la base, la etapa, el estado y los hallazgos por prioridad
(«Bloquea el merge», «Conviene arreglar», «Decide el equipo»). Citá archivo,
línea y criterio o regla afectados.
