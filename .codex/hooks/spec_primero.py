"""Hook preToolUse de Codex: primero el spec, después el código.

Frena la edición de código si la rama no es de una fase (MDA-n) o si la fase no tiene su
specs/*/spec.md. Deja editar siempre specs/, docs/, .codex/ y los .md: el spec se puede escribir
sin spec.

Recibe el evento como JSON por stdin y responde JSON por stdout. Ante cualquier error inesperado
deja pasar (falla abierto): es un freno de equipo, no un control de seguridad.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

LIBRES = ("specs/", "docs/", ".codex/", ".agents/", ".github/")
CLAVE = re.compile(r"MDA-\d+", re.IGNORECASE)


def responder(permiso, usuario="", agente=""):
    salida = {"permission": permiso}
    if usuario:
        salida["user_message"] = usuario
    if agente:
        salida["agent_message"] = agente
    print(json.dumps(salida))
    sys.exit(0)


def rutas_del_evento(evento):
    """Junta los valores que parecen rutas de archivo, sin depender del nombre exacto del campo."""
    rutas = []

    def recorrer(valor, clave=""):
        if isinstance(valor, dict):
            for k, v in valor.items():
                recorrer(v, k)
        elif isinstance(valor, list):
            for v in valor:
                recorrer(v, clave)
        elif isinstance(valor, str) and ("path" in clave.lower() or clave.lower() in ("file", "target")):
            rutas.append(valor)

    recorrer(evento.get("tool_input", evento))
    return rutas


def relativa(ruta, raiz):
    p = Path(ruta)
    try:
        p = p.resolve().relative_to(raiz.resolve())
    except (ValueError, OSError):
        pass
    return p.as_posix()


def es_libre(ruta):
    return ruta.startswith(LIBRES) or ruta.endswith(".md") or ("/" not in ruta and ruta.startswith("."))


def main():
    try:
        evento = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        responder("allow")

    raiz = Path.cwd()
    rutas = [relativa(r, raiz) for r in rutas_del_evento(evento)]
    if not rutas or all(es_libre(r) for r in rutas):
        responder("allow")

    rama = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    clave = CLAVE.search(rama)
    if not clave:
        responder(
            "deny",
            f"Hook spec_primero: estás en '{rama}'. El código se escribe en la rama de una fase (MDA-n-...).",
            "No edites código fuera de la rama de una fase. Pedile al equipo que corra $siguiente-fase "
            "o que cree la rama MDA-n-<slug>.",
        )

    clave = clave.group(0).upper()
    # La fase de un spec es la que nombra su encabezado (título o línea «Historia:»), no cualquier
    # mención: un spec suele citar otras fases en «Fuera de alcance».
    propia = re.compile(rf"(?<![\w-]){clave}(?!\d)", re.IGNORECASE)
    for spec in raiz.glob("specs/*/spec.md"):
        encabezado = spec.read_text(encoding="utf-8", errors="ignore").splitlines()[:5]
        if any(propia.search(linea) for linea in encabezado):
            responder("allow")

    responder(
        "deny",
        f"Hook spec_primero: la fase {clave} todavía no tiene spec en specs/*/spec.md.",
        f"No escribas código de {clave} sin su spec. Proponé correr $siguiente-fase para escribirlo primero.",
    )


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # falla abierto
        responder("allow")
