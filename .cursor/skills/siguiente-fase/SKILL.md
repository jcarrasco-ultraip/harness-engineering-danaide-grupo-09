---
name: siguiente-fase
description: Arranca la próxima fase del backlog. Toma la primera casilla sin marcar de specs/backlog.md, crea la rama de la fase, entrevista al equipo y escribe specs/NNN-<slug>/spec.md con criterios EARS. Usar cuando el equipo pide "¿qué sigue?", "arrancá la próxima fase" o "spec de la fase siguiente".
disable-model-invocation: true
---

# Siguiente fase

Arranca una fase nueva, del backlog al spec. **No planifica ni escribe código**: termina cuando el
spec está escrito y el equipo lo revisó.

> Ajustar al repo del grupo: si sus rutas o nombres difieren (otra carpeta de specs, otro formato de
> rama), cambiar este archivo, no el pedido al agente.

## Pasos

1. **Fase.** Leer `specs/backlog.md`. La fase es la primera casilla sin marcar (`- [ ]`). Anotar
   el número de fase `NNN` que figura en la casilla, con sus ceros iniciales, la clave de la historia
   `MDA-n` y su título. Si la fase anterior tiene una rama abierta sin mergear, avisar y frenar.
2. **Historia.** Abrir el enlace «Historia» de la casilla y leer la historia correspondiente a
   `MDA-n`.
3. **Rama.** Desde la rama base del grupo (normalmente `main`, actualizada con `git pull`):
   `git switch -c MDA-n-<slug>` (slug corto en minúsculas, con guiones). Si no está claro cuál es la
   rama base, preguntar.
4. **Contexto.** Leer `constitution.md` y los specs de las fases ya cerradas, para no repetir lo que
   ya está acordado ni contradecirlo.
5. **Entrevista.** Hacer **una pregunta por vez**, como máximo cinco, solo sobre lo que la historia
   no resuelve. Las preguntas de stack van a la constitución y las de diseño técnico van al plan:
   no se preguntan acá.
6. **Spec.** Escribir `specs/NNN-<slug>/spec.md` con el número `NNN` anotado en el paso 1.
   Por ejemplo, la fase `008` usa `specs/008-<slug>/spec.md`. Usar esta estructura:

   ```markdown
   # MDA-n — <título>

   Historia: <link al issue o al README>.

   ## Contexto
   ## Historias
   ## Criterios
   - **R1.** <EARS: When / While / If ... then / Where / The system shall ...>
   ## Fuera de alcance
   ## Preguntas abiertas
   ```

   Un solo «shall» por criterio. Ids `R1`, `R2`, ... correlativos. Si un criterio no se puede testear,
   reescribirlo o pasarlo a «Preguntas abiertas».
7. **Backlog.** En la línea de la fase en `specs/backlog.md`, sumar `→ [spec](NNN-<slug>/spec.md)`.
   No marcar la casilla: eso lo hace `cerrar-fase`.
8. **Cierre.** Mostrar el spec y la lista de preguntas abiertas. Commit
   `MDA-n: spec de <título>` y **frenar**. El plan arranca cuando una persona del equipo aprueba el
   spec.

## Tamaño

Si el spec pasa de unos 12 criterios, proponer partir la fase en dos y anotar la segunda en el
backlog, debajo de la actual.
