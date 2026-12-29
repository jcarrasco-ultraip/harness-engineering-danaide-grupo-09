---
name: cerrar-fase
description: Verifica el cierre de una fase, prepara su PR y lo integra cuando el equipo lo pide. Usar ante pedidos como "cerrá la fase", "terminamos MDA-n" o "mergeá el PR de fase".
---

# Cerrar fase

Para operar en GitHub, preferí `gh` desde la terminal. Identificá el fork con
`git remote get-url origin` y pasá `--repo <fork>` en los comandos de PR. Si
Codex bloquea la conexión, repetí el comando con permiso puntual de red y
verificá la sesión con `gh auth status --hostname github.com` bajo ese mismo
permiso. Si la sesión sigue sin funcionar, usá una sesión web autenticada o
pedí que autentiquen `gh`.

1. **Fase.** Identificá el PR de la fase indicada o de la rama actual en el fork
   de `origin`. Confirmá la clave MDA, el spec y la rama de integración. Si hay
   ambigüedad, pedí el número de PR. Si ya se integró, comprobá la casilla en
   `main` e informá cualquier discrepancia sin duplicar el PR.
   Si el PR ya contiene la evidencia de cierre y el pedido es registrar la
   aprobación o mergearlo, seguí con la integración autorizada del paso 6.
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
6. **Integración autorizada.** Si el pedido llega para un PR de fase ya preparado,
   confirmá su estado y revisá el diff vigente antes de operar. Si el pedido es
   de preparación, dejá el PR listo para otro integrante.
   - Consultá `gh pr view <número> --repo <fork> --json state,isDraft,baseRefName,headRefOid,reviewDecision`
     y `gh pr checks <número> --repo <fork>`. Confirmá que el PR esté abierto,
     listo para revisión, apunte a `main` y tenga CI aprobada.
   - Si otro integrante con permisos pide registrar su aprobación y la cuenta
     activa es la suya, usá `gh pr review <número> --repo <fork> --approve`.
     La aprobación vigente de otro integrante es un requisito del merge.
   - Con el merge autorizado, volvé a consultar el PR para confirmar la aprobación
     y que el SHA siga siendo el revisado. Ejecutá
     `gh pr merge <número> --repo <fork> --merge --match-head-commit <SHA>`.
     Si GitHub bloquea el merge o cambió el SHA, informá el estado del PR.
   - Confirmá el resultado con
     `gh pr view <número> --repo <fork> --json state,mergeCommit` y verificá la
     casilla en `main` después del merge. Proponé ajustes a las fases siguientes
     si hay motivos. Los cambios de orden o tamaño requieren acuerdo del equipo.
