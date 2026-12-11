"""Hook beforeShellExecution de Cursor: los tres carriles de la clase 2 para la terminal.

- Nunca (deny): push a main, push forzado, saltear los hooks de git (--no-verify), borrados
  recursivos forzados, ejecutar un script bajado de internet y leer archivos .env.
- Con OK (ask): cualquier otro git push. Cursor le pregunta a la persona antes de correrlo.
- Solo (allow): el resto.

Recibe el evento como JSON por stdin ({"command": ..., "cwd": ...}) y responde JSON por stdout.
Va con failClosed: true en hooks.json: si este script se rompe, Cursor frena el comando en lugar de
dejarlo pasar. Por eso, ante un error propio, responde deny y lo explica.
"""
import json
import re
import subprocess
import sys

NUNCA = [
    (re.compile(r"\bgit\s+push\b[^\n;&|]*\s(?:\S+:)?(?:refs/heads/)?(?:main|master)\b"),
     "push directo a main: el cambio entra por PR, revisado por otra persona"),
    (re.compile(r"\bgit\s+push\b[^\n;&|]*\s(?:--force(?:-with-lease)?\b|-f\b)"),
     "push forzado: reescribe la historia compartida"),
    (re.compile(r"--no-verify\b"),
     "--no-verify saltea los hooks de git del equipo"),
    (re.compile(r"\brm\s+-(?:[a-z]*r[a-z]*f|[a-z]*f[a-z]*r)\b|\bRemove-Item\b[^\n;]*-Recurse[^\n;]*-Force", re.I),
     "borrado recursivo forzado"),
    (re.compile(r"\b(?:curl|wget|iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b"
                r"|\b(?:curl|wget|iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^\n]*\|\s*(?:iex|Invoke-Expression|python3?)\b", re.I),
     "ejecutar un script bajado de internet sin revisarlo"),
    (re.compile(r"(?<![\w.-])\.env(?:\.(?!example\b)[\w-]+)?(?![\w.-])"),
     "leer o tocar un .env: los secretos no entran al contexto del agente"),
]
CON_OK = re.compile(r"\bgit\s+push\b")


def responder(permiso, usuario="", agente=""):
    salida = {"permission": permiso}
    if usuario:
        salida["user_message"] = usuario
    if agente:
        salida["agent_message"] = agente
    print(json.dumps(salida, ensure_ascii=False))
    sys.exit(0)


def rama_actual(cwd):
    resultado = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True,
                               text=True, cwd=cwd or None)
    return resultado.stdout.strip()


def decidir(comando, rama=""):
    """Devuelve (permiso, motivo). Separada de main para poder testearla."""
    for patron, motivo in NUNCA:
        if patron.search(comando):
            return "deny", motivo
    if CON_OK.search(comando):
        if rama in ("main", "master") and not re.search(r"\bgit\s+push\s+\S+\s+\S+", comando):
            return "deny", "push parado en main: el cambio entra por PR"
        return "ask", "push: confirmalo antes de que salga del equipo"
    return "allow", ""


def main():
    evento = json.loads(sys.stdin.read() or "{}")
    comando = evento.get("command", "")
    rama = rama_actual(evento.get("cwd")) if CON_OK.search(comando) else ""
    permiso, motivo = decidir(comando, rama)
    if permiso == "deny":
        responder("deny", f"Hook comandos: frenado ({motivo}).",
                  f"No corras este comando: {motivo}. Si hace falta, pedile a una persona del equipo que lo haga.")
    if permiso == "ask":
        responder("ask", f"Hook comandos: {motivo}.", "Esperá la confirmación de la persona.")
    responder("allow")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:  # falla cerrado: ante la duda, no se corre
        responder("deny", f"Hook comandos: error al evaluar el comando ({error}).",
                  "El hook de comandos falló; no corras el comando y avisá al equipo.")
