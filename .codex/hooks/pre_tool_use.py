"""Adapta los eventos de Codex a los controles del equipo."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

import comandos
import contexto
import migraciones_inmutables


def verificar(evento):
    entrada = evento["tool_input"]["command"]
    cwd = Path(evento["cwd"]).resolve()
    if evento["tool_name"] == "Bash":
        permiso, motivo = comandos.decidir(entrada, cwd=str(cwd))
        if permiso == "deny":
            return motivo
        # La confirmación del push se configura en rules/push.rules.
        rutas = shlex.split(entrada, comments=True, posix=False)
    else:
        rutas = re.findall(r"^\*\*\* (?:(?:Add|Delete|Update) File|Move to): (.+)$",
                           entrada, re.MULTILINE)
        if not rutas:
            return "Parche sin rutas verificables."
    for ruta in rutas:
        permiso, motivo = contexto.decidir(ruta.strip().strip("\"'"))
        if permiso == "deny":
            return motivo
    if evento["tool_name"] == "apply_patch":
        raiz = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"],
                                            cwd=cwd, text=True).strip())
        archivos = {"files": [{"path": str(cwd / ruta.strip())} for ruta in rutas]}
        permiso, motivo = migraciones_inmutables.decidir(archivos, raiz)
        if permiso == "deny":
            return motivo
        script = Path(__file__).resolve().with_name("spec_primero.py")
        salida = subprocess.check_output([sys.executable, str(script)], cwd=raiz,
                                         input=json.dumps(archivos), text=True)
        return json.loads(salida).get("user_message")


if __name__ == "__main__":
    try:
        rechazo = verificar(json.load(sys.stdin))
    except Exception:
        rechazo = "No se pudo verificar la operación. Revisá el evento y origin/main."
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": rechazo,
    }} if rechazo else {}))
