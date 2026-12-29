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


# PreToolUse no admite "ask". Delegar solo comandos simples cubiertos por push.rules.
PUSH_CON_CONFIRMACION = re.compile(
    r"[ \t]*git[ \t]+(?:-C[ \t]+\.[ \t]+)?push(?:[ \t]+[\w./:@=,+%'\-\"~]+)*[ \t]*"
)


def verificar(evento):
    entrada = evento["tool_input"]["command"]
    cwd = Path(evento["cwd"]).resolve()
    if evento["tool_name"] == "Bash":
        permiso, motivo = comandos.decidir(entrada, cwd=str(cwd))
        if permiso == "deny":
            return motivo
        if permiso == "ask" and not PUSH_CON_CONFIRMACION.fullmatch(entrada):
            return ("Para pedir confirmación, ejecutá git push por separado desde el "
                    "directorio del repositorio de destino, sin envoltorios ni comandos adicionales.")
        # Separar los operadores incluso sin espacios y preservar las rutas de Windows.
        rutas = shlex.shlex(entrada, posix=False, punctuation_chars=True)
        rutas.whitespace_split = True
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
