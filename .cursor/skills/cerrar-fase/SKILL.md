---
name: cerrar-fase
description: Cierra la fase en curso. Verifica que cada criterio R<n> del spec tenga su test y que los tests pasen, marca la casilla en specs/backlog.md, arma el PR con la tabla de trazabilidad y propone el replanning. Usar cuando el equipo dice "cerrá la fase", "armá el PR" o "terminamos MDA-n".
disable-model-invocation: true
---

# Cerrar fase

Lleva una fase terminada hasta el PR. **No mergea**: el merge lo hace una persona del grupo después
de revisar.

> Ajustar al repo del grupo: el comando y la carpeta de tests van en `COMANDO_TESTS` y
> `CARPETA_TESTS`, al principio de `verificar_cierre.py` (con Docker, ahí va el comando del compose).

Instalá el parser CommonMark con `python -m pip install -r requirements-harness.txt`
en el entorno que ejecutará el verificador.

## Pasos

1. **Fase.** Sacar la historia `MDA-n` del nombre de la rama y buscar su spec en
   `specs/*/spec.md`. Si no hay spec, frenar: sin spec no hay fase que cerrar.
2. **Verificación.** Ejecutar `python .cursor/skills/cerrar-fase/verificar_cierre.py`. Este comando
   identifica la fase y el spec, corre los tests, comprueba un test aprobado por cada criterio y
   recién entonces marca la casilla del backlog. No marques la casilla por otra vía.
3. **Si dice «NO SE CIERRA».** Mostrar su salida: qué criterios tienen test y cuáles no, o por qué
   no corrieron los tests. Para los criterios sin test, proponer el nombre de cada test
   (`test_r<n>_<qué verifica>`) sin escribirlos: se escriben solo con OK explícito, y después se
   vuelve al paso 2. **Terminar ahí:** no marcar la casilla y no preparar ni abrir un PR de cierre,
   aunque pidan anotar los faltantes en el PR. Una excepción necesita cambiar primero el proceso con
   el equipo; una respuesta ambigua no autoriza a cerrar.
4. **Backlog.** La casilla la marca el verificador solo cuando todos los controles pasaron. Verificar
   el diff antes de seguir. La correspondencia por nombre no prueba que un test sea correcto: el
   revisor debe leerlo y compararlo con el criterio.
5. **PR.** Escribir el cuerpo del PR:
   - historia y link al spec;
   - la tabla de trazabilidad;
   - decisiones y desvíos: lo que el código descubrió y el spec no decía, y qué se hizo (reintentar,
     replanear o escalar);
   - qué tiene que mirar quien revisa.

   El PR va **contra el main del fork**, no contra el repo de la cursada. Con `gh` disponible, sacar
   el fork de `git remote get-url origin` y usar
   `gh pr create --repo <usuario>/<fork> --base main --title "MDA-n: <título>" --body-file <archivo>`.
   Sin `--repo`, con un remoto `upstream`, `gh` puede apuntar al repo de la cursada. Si no hay `gh`,
   mostrar el cuerpo para pegarlo y recordar que en la web la *base repository* es el fork.
6. **Replanning.** Releer las fases que siguen en el backlog y proponer cambios de orden o de tamaño,
   con una línea de por qué. No cambiar el backlog sin OK del equipo.
