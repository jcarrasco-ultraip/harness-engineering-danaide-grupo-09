---
name: cerrar-fase
description: Verifica la fase integrada, incluye el cierre del backlog en su PR y prepara la revisión final. Usar cuando el equipo dice "cerrá la fase" o "terminamos MDA-n".
---

# Cerrar fase

1. **Fase.** Identificá el PR de la fase indicada o de la rama actual en el fork
   de `origin`. Confirmá la clave MDA, el spec y la rama de integración. Si hay
   ambigüedad, pedí el número de PR. Si ya se integró, comprobá la casilla en
   `main` e informá cualquier discrepancia sin duplicar el PR.
2. **Tareas.** Usá `$revisar-tareas` para cotejar `tasks.md` con los PRs de esa
   fase y revisar los pendientes en orden de dependencias. Si el equipo autorizó
   integrar, hacelo con los controles de ese skill. Frená si falta integrar
   alguna tarea o si el PR de fase todavía apunta a una base provisional.
3. **Revisión.** Trabajá en la rama de fase actualizada y usá `$revisar-tareas` sobre el diff
   completo contra `main` del fork. Verificá cada criterio contra el contenido de
   sus tests. Si hay bloqueos, informalos y frená.
4. **Verificación.** Desde la raíz, con Docker Compose y las dependencias de
   `requirements-harness.txt`, ejecutá
   `python .agents/skills/cerrar-fase/verificar_cierre.py --marcar`.
   Sin `--marcar` solo verifica. Si dice «NO SE CIERRA», mostrá el diagnóstico,
   proponé los tests faltantes y frená sin preparar el cierre.
5. **Backlog y PR.** Revisá que solo cambie la casilla de la fase. Incluí ese
   cambio en un commit y publicalo en la rama de integración. Actualizá el PR existente con historia,
   spec, tareas, trazabilidad, evidencia, desvíos y puntos a revisar.
   Usá `gh api --method PATCH 'repos/<fork>/pulls/<número>' --field 'body=@<archivo>' --silent`.
6. **Cierre.** Dejá el PR listo para revisión de otro integrante. El equipo
   integra con CI aprobada. El merge a `main` hace efectivo el cierre.
   Tras el merge verificá la casilla y proponé ajustes a las fases siguientes solo
   si hay motivos. No cambies su orden o tamaño sin acuerdo.
