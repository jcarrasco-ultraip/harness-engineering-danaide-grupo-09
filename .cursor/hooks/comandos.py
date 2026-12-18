"""Hook beforeShellExecution de Cursor: los tres carriles de la clase 2 para la terminal.

- Nunca (deny): push a main, push forzado, saltear los hooks de git (--no-verify), borrados
  recursivos forzados, ejecutar un script bajado de internet y leer archivos .env.
- Con OK (ask): git push con destino verificable fuera de main. Cursor pide confirmación.
- Solo (allow): el resto.

Recibe el evento como JSON por stdin ({"command": ..., "cwd": ...}) y responde JSON por stdout.
Va con failClosed: true en hooks.json: si este script se rompe, Cursor frena el comando en lugar de
dejarlo pasar. Por eso, ante un error propio, responde deny y lo explica.
"""
import argparse
from io import StringIO
from itertools import groupby
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from contexto import ENV_SENSIBLE

NUNCA = [
    (re.compile(r"--no-verify\b"),
     "--no-verify saltea los hooks de git del equipo"),
    (re.compile(r"\brm\s+-(?:[a-z]*r[a-z]*f|[a-z]*f[a-z]*r)\b|\bRemove-Item\b[^\n;]*-Recurse[^\n;]*-Force", re.I),
     "borrado recursivo forzado"),
    (re.compile(r"\b(?:curl|wget|iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b"
                r"|\b(?:curl|wget|iwr|Invoke-WebRequest|irm|Invoke-RestMethod)\b[^\n]*\|\s*(?:iex|Invoke-Expression|python3?)\b", re.I),
     "ejecutar un script bajado de internet sin revisarlo"),
    (ENV_SENSIBLE,
     "leer o tocar un .env: los secretos no entran al contexto del agente"),
]
GIT = re.compile(r"(?:^|[/\\])git(?:\.exe)?$", re.I)
POWERSHELL = re.compile(r"(?:^|[/\\])(?:pwsh|powershell)(?:\.exe)?$", re.I)
POWERSHELL_LITERAL = re.compile(
    r"\s*(?:pwsh|powershell)(?:\.exe)?(?:[ \t]+-NoProfile)?[ \t]+-Command[ \t]+'((?:[^']|'')*)'\s*",
    re.I,
)
MENCION_PUSH_GIT = re.compile(r"\bgit(?:\.exe)?\b[^;&|\n]*?\bpush\b", re.I)
SEPARADORES = frozenset(";&|()\n")
PREFIJOS_SHELL = {"!", "{", "builtin", "command", "do", "elif", "else", "if", "then", "time", "until", "while"}
CAMBIOS_DIRECTORIO = {
    "cd", "chdir", "popd", "pushd", "sl", "pop-location", "push-location", "set-location",
}
CAMBIOS_RAMA = {"checkout", "switch"}
RENOMBRAR_RAMA = re.compile(r"--mo(?:ve?)?|-[A-Za-z]*[mM][A-Za-z]*")
RAMAS_PROTEGIDAS = {"main", "master"}
DESTINO_INCIERTO = "push sin destino verificable: indicá el remoto y un refspec de rama concreto"
PUSH_OPACO = "ejecutá el push como un comando separado para verificar su destino"


class PushOpaco(Exception):
    """Hay un push reconocible dentro de un comando de PowerShell opaco."""


def responder(permiso, usuario="", agente=""):
    salida = {"permission": permiso}
    if usuario:
        salida["user_message"] = usuario
    if agente:
        salida["agent_message"] = agente
    print(json.dumps(salida, ensure_ascii=False))
    sys.exit(0)


def rama_actual(cwd):
    resultado = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
                               capture_output=True, text=True, cwd=cwd, timeout=2)
    return resultado.stdout.strip()


class EntradaShell(StringIO):
    def readline(self, size=-1):
        linea = super().readline(size)
        if linea.endswith("\n"):
            # shlex lee el comentario con readline. El salto separa comandos.
            self.seek(self.tell() - 1)
            return linea[:-1]
        return linea


def invocaciones_push(comando, cwd, powershell=False):
    lexer = shlex.shlex(EntradaShell(comando), posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace_split = True
    lexer.whitespace = " \t\r"
    if powershell or os.name == "nt":
        lexer.escape = ""
    directorio_shell = Path(cwd) if cwd else None
    rama_incierta = False
    for separador, tokens in groupby(lexer, key=lambda token: bool(token) and set(token) <= SEPARADORES):
        if separador:
            continue
        segmento = list(tokens)
        prefijos = iter(token.lower() for token in segmento)
        inicio = next(prefijos, "")
        while inicio in PREFIJOS_SHELL:
            prefijo = inicio
            inicio = next(prefijos, "")
            if prefijo == "time" and inicio == "-p":
                inicio = next(prefijos, "")
        if inicio in CAMBIOS_DIRECTORIO:
            # El cambio se evalúa en el shell; una ruta relativa de Git tampoco fija el directorio.
            directorio_shell = None
        envoltorio_opaco = POWERSHELL.search(inicio) or (powershell and not GIT.search(inicio))
        if envoltorio_opaco and MENCION_PUSH_GIT.search(" ".join(segmento)):
            raise PushOpaco
        for indice, token in enumerate(segmento):
            if not GIT.search(token):
                continue
            argumentos = iter(segmento[indice + 1:])
            directorio = directorio_shell
            cambia_config = False
            for argumento in argumentos:
                if argumento == "push":
                    yield list(argumentos), directorio, cambia_config, rama_incierta
                    break
                if argumento == "checkout" and next(argumentos, None) == "--":
                    # «checkout -- ruta» restaura archivos desde el índice y conserva HEAD.
                    break
                if argumento in CAMBIOS_RAMA or (
                    argumento == "branch" and any(RENOMBRAR_RAMA.fullmatch(opcion) for opcion in argumentos)
                ):
                    # Un -C posterior también puede apuntar al checkout cuya rama cambió.
                    rama_incierta = True
                    break
                if argumento.startswith("-C"):
                    ruta = next(argumentos, "") if argumento == "-C" else argumento[2:]
                    if any(caracter in ruta for caracter in "$`") or (os.name == "nt" and "%" in ruta):
                        directorio = None
                    elif Path(ruta).is_absolute():
                        directorio = Path(ruta)
                    elif directorio is not None:
                        directorio /= ruta
                elif argumento.startswith("-"):
                    cambia_config = True
                    if argumento in {"-c", "--config-env", "--git-dir", "--work-tree", "--namespace"}:
                        next(argumentos, None)
                else:
                    break
            break


class OpcionesPush(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def destino_push(argumentos, rama, cwd, cambia_config, rama_incierta):
    parser = OpcionesPush(add_help=False, allow_abbrev=False)
    parser.add_argument("-f", "--force", "--force-with-lease", dest="forzado", action="store_true")
    parser.add_argument("--all", "--branches", "--mirror", "--prune", dest="varias_ramas", action="store_true")
    parser.add_argument("--tags", action="store_true")
    parser.add_argument("--repo")
    parser.add_argument("-o", "--push-option", "--receive-pack", "--exec", action="append")
    parser.add_argument(
        "--porcelain", "--follow-tags", "--no-follow-tags", "--atomic", "--no-atomic", "--progress", "--no-progress",
        "--force-if-includes", "--no-force-if-includes", "--signed", "--no-signed", "--verify",
        "--thin", "--no-thin", "-u", "--set-upstream", "-n", "--dry-run", "-v", "--verbose",
        "-q", "--quiet", "-4", "--ipv4", "-6", "--ipv6", action="store_true",
    )
    parser.add_argument("-d", "--delete", action="store_true")
    parser.add_argument("argumentos", nargs="*")
    if any(arg.startswith("--force-with-lease=") for arg in argumentos):
        return "push forzado: reescribe la historia compartida"
    try:
        opciones = parser.parse_intermixed_args(argumentos)
    except ValueError:
        return DESTINO_INCIERTO
    remoto, *refspecs = opciones.argumentos or [opciones.repo]
    if opciones.forzado or any(ref.startswith("+") for ref in refspecs):
        return "push forzado: reescribe la historia compartida"
    if opciones.varias_ramas:
        return DESTINO_INCIERTO

    # Sin destino explícito, Git puede aplicar la configuración local del remoto.
    destinos = []
    usa_rama_actual = not refspecs and not opciones.tags
    implicitos = usa_rama_actual
    refs = iter(refspecs)
    for ref in refs:
        if ref == "tag":
            next(refs, None)
            continue
        _, separador, destino = ref.rpartition(":")
        implicitos |= not separador and not opciones.delete
        if not destino or any(caracter in destino for caracter in "*$`") or (separador and destino == "HEAD"):
            return DESTINO_INCIERTO
        if destino == "@" and not separador and not opciones.delete:
            destino = "HEAD"
        elif destino.startswith("refs/heads/"):
            destino = destino.removeprefix("refs/heads/")
        else:
            # Reconocer la abreviatura sin convertir un destino literal en HEAD.
            rama_destino = destino.removeprefix("heads/")
            if rama_destino in RAMAS_PROTEGIDAS:
                destino = rama_destino
        destinos.append(destino)

    consulta_rama = usa_rama_actual or "HEAD" in destinos
    if cwd is None and (implicitos or consulta_rama):
        return DESTINO_INCIERTO
    if consulta_rama:
        if rama_incierta:
            return DESTINO_INCIERTO
        if rama is None:
            rama = rama_actual(cwd)
        if not rama:
            return DESTINO_INCIERTO
        if usa_rama_actual:
            destinos.append(rama)
    if any((rama if destino == "HEAD" else destino) in RAMAS_PROTEGIDAS for destino in destinos):
        return "push directo a main: el cambio entra por PR, revisado por otra persona"
    if implicitos and (cambia_config or configuracion_push_ambigua(remoto, usa_rama_actual, cwd)):
        return DESTINO_INCIERTO
    return ""


def configuracion_push_ambigua(remoto, sin_refspec, cwd):
    resultado = subprocess.run(
        ["git", "config", "--null", "--get-regexp", r"^(push\.default|remote\..*\.(push|mirror))$"],
        capture_output=True, text=True, cwd=cwd, timeout=2,
    )
    if resultado.returncode not in (0, 1):
        return True
    for entrada in resultado.stdout.split("\0"):
        clave, _, valor = entrada.partition("\n")
        if clave == "push.default" and sin_refspec and valor not in {"simple", "current", "nothing"}:
            return True
        # Sin remoto en la línea de comandos, Git lo elige según la configuración.
        if clave.startswith("remote.") and (not remoto or clave.rsplit(".", 1)[0] == f"remote.{remoto}"):
            return True
    return False


def decidir(comando, rama=None, cwd=None):
    """Devuelve (permiso, motivo). Separada de main para poder testearla."""
    powershell = POWERSHELL_LITERAL.fullmatch(comando)
    if powershell:
        comando = powershell[1].replace("''", "'")
        if any(caracter in comando for caracter in "$`") and MENCION_PUSH_GIT.search(comando):
            return "deny", PUSH_OPACO
    for patron, motivo in NUNCA:
        if patron.search(comando):
            return "deny", motivo
    if "push" not in comando:
        return "allow", ""
    pide_ok = False
    try:
        for argumentos, directorio, cambia_config, rama_incierta in invocaciones_push(comando, cwd, bool(powershell)):
            motivo = destino_push(argumentos, rama, directorio, cambia_config, rama_incierta)
            if motivo:
                return "deny", motivo
            pide_ok = True
    except PushOpaco:
        return "deny", PUSH_OPACO
    except ValueError:
        return "deny", DESTINO_INCIERTO
    if pide_ok:
        return "ask", "push: confirmalo antes de que salga del equipo"
    return "allow", ""


def main():
    evento = json.loads(sys.stdin.read() or "{}")
    comando = evento.get("command", "")
    permiso, motivo = decidir(comando, cwd=evento.get("cwd"))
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
