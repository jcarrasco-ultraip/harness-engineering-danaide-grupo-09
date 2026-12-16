"""Hook beforeReadFile de Cursor: qué archivos no entran al contexto del agente.

Niega la lectura de secretos: .env (salvo .env.example), claves y certificados (.pem, .key, .p12,
.pfx), la carpeta secrets/ y las credenciales de herramientas (.npmrc, .pypirc, mcp.json). Lo que el
agente lee viaja al proveedor del modelo: un secreto leído ya salió de la máquina.

Recibe el evento como JSON por stdin ({"file_path": ..., "content": ...}) y responde JSON por stdout.
Va con failClosed: true en hooks.json. Ante un error propio, niega la lectura.
"""
import json
import re
import sys
from pathlib import PurePosixPath

PROHIBIDOS = [
    (re.compile(r"(?:^|/)\.env(?:\.(?!example$)[\w.-]+)?$"), "un .env con secretos"),
    (re.compile(r"\.(?:pem|key|p12|pfx)$", re.I), "una clave o un certificado"),
    (re.compile(r"(?:^|/)secrets?/"), "la carpeta de secretos"),
    (re.compile(r"(?:^|/)(?:\.npmrc|\.pypirc|\.netrc|mcp\.json)$"), "credenciales de una herramienta"),
]


def responder(permiso, usuario=""):
    salida = {"permission": permiso}
    if usuario:
        salida["user_message"] = usuario
    print(json.dumps(salida, ensure_ascii=False))
    sys.exit(0)


def decidir(ruta):
    """Devuelve (permiso, motivo). Separada de main para poder testearla."""
    normalizada = PurePosixPath(ruta.replace("\\", "/")).as_posix()
    for patron, motivo in PROHIBIDOS:
        if patron.search(normalizada):
            return "deny", motivo
    return "allow", ""


def main():
    evento = json.loads(sys.stdin.read() or "{}")
    permiso, motivo = decidir(evento.get("file_path", ""))
    if permiso == "deny":
        responder("deny", f"Hook contexto: el agente no lee {motivo} ({evento.get('file_path')}).")
    responder("allow")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as error:  # falla cerrado
        responder("deny", f"Hook contexto: error al evaluar la lectura ({error}).")
