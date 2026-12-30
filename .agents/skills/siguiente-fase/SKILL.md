---
name: siguiente-fase
description: Preparar o retomar una fase del backlog, acordar el spec y organizar sus tareas en un PR de fase. Usar al preguntar qué sigue o al iniciar o retomar una fase.
---

# Siguiente fase

Preparar la fase sin implementar. Al retomar, conservar lo acordado y continuar desde el primer paso pendiente.

## Pasos

1. **Fase.** Actualizar `origin/main` y leer allí `specs/backlog.md`. Tomar la primera casilla
   sin marcar del tramo activo o retomar la fase indicada. Anotar el número `NNN` con sus ceros,
   la clave `MDA-n` y el título. Consultar los PRs del fork de `origin` en todos los estados.
   Si la fase ya se integró en `main` y sigue sin marcar, informar el desajuste sin recrearla.
2. **Historia.** Abrir el enlace «Historia» de la casilla y leer la historia correspondiente a
   `MDA-n`.
3. **Rama.** Identificar la rama de integración y su PR por clave exacta y destino, distinguiendo
   los PRs de tarea que apuntan a ella. Reutilizar la rama y el PR existentes. Ante ambigüedad,
   preguntar. Solo para una fase nueva, usar `git switch -c MDA-n-<slug> --no-track origin/main`.
4. **Contexto.** Leer `constitution.md` y los specs de las fases ya cerradas, para no repetir lo que
   ya está acordado ni contradecirlo.
5. **Entrevista.** Hacer **una pregunta por vez**, como máximo cinco, solo sobre lo que la historia
   no resuelve. Las preguntas de stack van a la constitución y las de diseño técnico van al plan:
   no se preguntan acá.
6. **Spec.** Escribir `specs/NNN-<slug>/spec.md` con el número `NNN` anotado en el paso 1.
   Por ejemplo, la fase `008` usa `specs/008-<slug>/spec.md`. Usar esta estructura:

   ```markdown
   # MDA-n — <título>

   Historia: <enlace a la historia de origen>.

   ## Contexto
   ## Historias
   ## Criterios
   - **R1.** CUANDO <evento>, el sistema DEBERÁ <resultado observable>.
   ## Fuera de alcance
   ## Preguntas abiertas
   ```

   Una sola obligación por criterio EARS. Ids `R1`, `R2`, ... correlativos. Si un criterio no se puede testear,
   reescribirlo o pasarlo a «Preguntas abiertas».
7. **Backlog.** En la línea de la fase en `specs/backlog.md`, sumar `→ [spec](NNN-<slug>/spec.md)`
   si falta. La casilla la marca `cerrar-fase`.
8. **PR de fase.** Commit `MDA-n: spec de <título>`. Si falta el PR, abrir un borrador con
   `gh pr create --repo <fork> --base main --head <rama-de-fase> --draft` tras publicar la rama.
   Enlazar el spec, mostrar las preguntas abiertas y **esperar la aprobación del spec**.
9. **Plan y tareas.** Con el spec acordado, resumir decisiones técnicas y validación en `plan.md`.
   En `tasks.md` usar la tabla de MDA-8 (`Tarea | Depende de | Entrega y validación | Criterios`).
   Al crear o actualizar el archivo, seguir la [regla de mantenimiento de `tasks.md`](../../../AGENTS.md#mantenimiento-de-tasksmd).
   Cubrir todos los criterios, sin ciclos. Publicar ambos documentos en la rama de fase.
   Cada Tnn tendrá una rama y un PR hacia la fase.
10. **Continuación.** Cruzar las tareas con los PRs abiertos e integrados cuya base sea la rama
    de fase. Mostrar qué tareas faltan, cuáles pueden hacerse en paralelo y qué dependencias
    las bloquean. Para revisar e integrar las ya abiertas, usar `revisar-tareas`.

## Tamaño

Si el spec pasa de 12 criterios, proponer dividirlo. Esperar el acuerdo del equipo antes de
cambiar el tamaño o el orden de las fases.
