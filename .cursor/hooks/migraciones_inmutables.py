"""Hook preToolUse (Write|Delete): las migraciones integradas son inmutables.

Consulta únicamente las rutas afectadas en la referencia local origin/main.
Recibe JSON por stdin y devuelve allow/deny por stdout. Falla cerrado.
Los hooks del proyecto se ejecutan desde su raíz; no consulta la red ni la base.
"""

import json
import os
from pathlib import Path
import subprocess
import sys

from spec_primero import rutas_del_evento


def responder(permiso, usuario=""):
    salida = {"permission": permiso}
    if usuario:
        salida["user_message"] = usuario
    print(json.dumps(salida, ensure_ascii=False))
    sys.exit(0)


def rutas_de_migraciones(rutas, raiz):
    """Revisa tanto la ruta escrita como su destino si contiene un enlace simbólico."""
    migraciones = set()
    for ruta in rutas:
        if not ruta:
            raise ValueError("El evento contiene una ruta vacía")
        archivo = Path(ruta)
        if not archivo.is_absolute():
            archivo = raiz / archivo
        for candidata in (Path(os.path.abspath(archivo)), archivo.resolve()):
            try:
                relativa = candidata.relative_to(raiz)
            except ValueError:
                continue
            if relativa.parts[:2] == ("migrations", "versions"):
                migraciones.add(relativa.as_posix())
    return sorted(migraciones)


def git(*argumentos, raiz):
    return subprocess.run(
        ["git", "--literal-pathspecs", *argumentos],
        cwd=raiz, capture_output=True, text=True, check=True, timeout=2,
    ).stdout


def decidir(evento, raiz):
    """Devuelve (permiso, motivo); los errores se convierten en deny en main."""
    rutas = rutas_del_evento(evento)
    if not rutas:
        raise ValueError("El evento Write/Delete no contiene rutas verificables")
    migraciones = rutas_de_migraciones(rutas, raiz.resolve())
    if not migraciones:
        return "allow", ""

    # Fija un commit para toda la operación y distingue referencia inválida de ruta ausente.
    objeto = git("show-ref", "--verify", "--hash", "refs/remotes/origin/main", raiz=raiz).strip()
    revision = git("rev-parse", "--verify", f"{objeto}^{{commit}}", raiz=raiz).strip()
    for ruta in migraciones:
        archivos = git(
            "ls-tree", "-z", "--name-only", "--full-tree", revision, "--", ruta,
            raiz=raiz,
        ).split("\0")
        if ruta in archivos:
            return "deny", (
                f"{ruta} ya existe en origin/main. Las migraciones integradas son inmutables; "
                "creá una nueva migración para cambiar el esquema."
            )
    return "allow", ""


def main():
    try:
        evento = json.loads(sys.stdin.read())
        permiso, motivo = decidir(evento, Path.cwd())
    except Exception:
        responder(
            "deny",
            "Hook migraciones_inmutables: no se pudo verificar la operación. "
            "Revisá las rutas del evento y la referencia local origin/main antes de reintentar.",
        )
    responder(permiso, f"Hook migraciones_inmutables: {motivo}" if motivo else "")


if __name__ == "__main__":
    main()
