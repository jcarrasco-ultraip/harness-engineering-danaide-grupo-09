---
name: cerrar-fase
description: Prepará o revisá el PR de fase de Mesa de Ayuda y, después de su merge en main del fork, registrá el cierre en el backlog. Usá esta skill ante pedidos como "cerrá la fase", "armá el PR" o "terminamos MDA-n".
disable-model-invocation: true
---

# Cerrar fase

Seguí [AGENTS.md](../../../AGENTS.md) y la [constitución](../../../constitution.md#forma-de-trabajo).
El merge del PR de fase cierra la fase. Lo hace una persona del grupo con CI aprobada
y revisión de otro integrante. Solo después se registra el cierre en el backlog.

Desde la raíz, identificá la clave `MDA-n`, su entrada en [el backlog](../../../specs/backlog.md)
y el PR de la rama de fase hacia `main` del fork indicado por `git remote get-url origin`.
Leé el spec, el plan y las tareas. Si falta el spec o hay dudas sobre la fase, frená.
Si el PR ya se integró, pasá directamente al registro del cierre.

## Antes del merge

1. Comprobá que los PR de tarea estén integrados según sus dependencias. Corré la
   suite completa con el proyecto aislado y los comandos de [AGENTS.md](../../../AGENTS.md#cómo-se-corre).
   Ejecutá el último `down` incluso si falla la suite. Corré el lint, la validación de
   Compose y los controles del plan. **No ejecutes `verificar_cierre.py` en esta etapa.**
2. Contrastá cada criterio `R<n>` con las pruebas aprobadas de la fase y revisá qué
   comprueban. Si fallan controles o faltan pruebas, informá la evidencia, proponé
   los nombres `test_r<n>_<comportamiento>` que falten y frená. No escribas esas
   pruebas sin el OK del equipo.
3. Prepará un único PR de fase hacia `main` del fork. Si ya existe, revisalo y evitá
   duplicarlo. Incluí historia, enlace al spec, tabla de criterios y tests, evidencia
   de validación, decisiones, desvíos y puntos para revisar. Con `gh`, indicá
   `--repo <usuario>/<fork>` y `--base main`. Sin `gh`, entregá el cuerpo para la web.
4. Mientras el PR esté pendiente, dejá la casilla sin marcar y frená.

## Registrar el cierre después del merge

1. Actualizá las referencias con `git fetch origin`. Usá una copia limpia en el
   commit de `origin/main`, por ejemplo una rama de registro creada desde esa referencia.
   Instalá el parser con `python3 -m pip install -r requirements-harness.txt` en el
   entorno del verificador. Se necesita acceso de lectura a la API pública de GitHub.
2. Reemplazá la clave y el número por los del **PR de fase** integrado. Por ejemplo,
   para MDA-8 y su PR #26, el comando es el siguiente.

   ```sh
   python3 .cursor/skills/cerrar-fase/verificar_cierre.py --fase MDA-8 --pr 26
   ```

   El verificador comprueba el PR de `origin`, su destino, la rama de fase y el
   commit integrado. Corre la suite con Docker Compose y PostgreSQL aislado.
   Solo marca la casilla si la suite pasa y cada criterio tiene un test aprobado.
3. Ante `NO SE CIERRA`, informá el motivo y frená. No marques la casilla a mano.
   Si pasa, revisá `git diff -- specs/backlog.md` y comprobá que solo cambió la
   casilla de la fase. No vuelvas a abrir el PR de fase.
4. Releé las fases pendientes y proponé ajustes justificados si hacen falta.
   Cambiar el orden o el tamaño de las fases requiere acuerdo del equipo.
