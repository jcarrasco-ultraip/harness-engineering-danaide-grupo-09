"""Gate de trazabilidad: una fase tachada en el backlog tiene un test por criterio.

Uso: python gates/trazabilidad.py
Lee specs/backlog.md. Para cada fase tachada ([x]) busca su spec y exige un test test_r<n>_... por
cada criterio R<n>. También reconoce prefijos combinados como test_r7_r10_r11_....
Si falta alguno, sale con 1: la casilla dice «terminado» y los tests no.
Las fases sin tachar no frenan: se informa su cobertura como aviso.

Es el mismo chequeo de nombres que hace cerrar-fase (verificar_cierre.py), corrido en el CI para
todos y no solo cuando alguien se acuerda de llamar la skill. Vincula por nombre: que el test de
verdad cubra el criterio lo sigue mirando una persona en el PR.
"""
import os
import re
import sys
from pathlib import Path

BACKLOG = Path("specs/backlog.md")
# Carpetas que no son del proyecto: el kit trae sus propios tests con nombres test_r<n>.
EXCLUIR = (".cursor", ".git", "gates", "evals", ".venv", "venv", "node_modules")

FASE = re.compile(r"^\s*[-*]\s+\[(?P<marca>[ xX])\]\s+(?P<resto>.*)$", re.M)
CLAVE = re.compile(r"MDA-\d+", re.I)
LINK_SPEC = re.compile(r"\]\(([^)]*spec\.md)\)")
CRITERIO = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?R(\d+)(?:\*\*|\s*[.:)–—-])", re.M | re.I)
TEST_POR_NOMBRE = re.compile(r"^\s*(?:async\s+)?def\s+test((?:_r\d+)+)(?:_|\()", re.M | re.I)


def anotar(nivel, mensaje):
    """Anotación de GitHub Actions (aparece en el PR); en local, una línea legible."""
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::{nivel}::{mensaje}")
    else:
        print(f"[{nivel}] {mensaje}")


def fases(backlog):
    for m in FASE.finditer(backlog):
        clave = CLAVE.search(m.group("resto"))
        if clave:
            link = LINK_SPEC.search(m.group("resto"))
            yield clave.group(0).upper(), m.group("marca").lower() == "x", link.group(1) if link else None


def spec_de(clave, link):
    """El spec de la fase: el del link del backlog o el que nombra la clave en su encabezado."""
    if link:
        ruta = (BACKLOG.parent / link).resolve()
        if ruta.exists():
            return ruta
    propia = re.compile(rf"(?<![\w-]){clave}(?!\d)", re.I)
    for spec in sorted(Path("specs").glob("*/spec.md")):
        encabezado = spec.read_text(encoding="utf-8", errors="ignore").splitlines()[:5]
        if any(propia.search(linea) for linea in encabezado):
            return spec
    return None


def tests_por_criterio():
    cubiertos = set()
    for archivo in Path(".").rglob("test_*.py"):
        if any(parte in EXCLUIR for parte in archivo.parts):
            continue
        texto = archivo.read_text(encoding="utf-8", errors="ignore")
        for prefijo in TEST_POR_NOMBRE.findall(texto):
            cubiertos.update(int(n) for n in re.findall(r"_r(\d+)", prefijo, re.I))
    return cubiertos


def lista(numeros):
    return ", ".join(f"R{n}" for n in sorted(numeros)) or "ninguno"


def main():
    if not BACKLOG.exists():
        print("Sin specs/backlog.md todavía: nada que verificar.")
        return 0
    cubiertos = tests_por_criterio()
    rama = os.environ.get("GITHUB_HEAD_REF", "")
    fallas = 0
    for clave, tachada, link in fases(BACKLOG.read_text(encoding="utf-8", errors="ignore")):
        spec = spec_de(clave, link)
        if spec is None:
            if tachada:
                anotar("error", f"{clave} está tachada pero no tiene spec en specs/*/spec.md.")
                fallas += 1
            continue
        criterios = {int(n) for n in CRITERIO.findall(spec.read_text(encoding="utf-8", errors="ignore"))}
        faltan = criterios - cubiertos
        if tachada and faltan:
            anotar("error", f"{clave} está tachada y le faltan tests: {lista(faltan)}.")
            fallas += 1
        elif tachada:
            print(f"{clave}: tachada, {len(criterios)} criterios con test.")
        elif criterios and not faltan and clave.lower() in rama.lower():
            anotar("warning", f"{clave}: todos los criterios tienen test y la casilla sigue sin tachar. "
                              "Si este PR cierra la fase, se tacha en el mismo PR.")
        elif criterios:
            anotar("notice", f"{clave} (sin tachar): con test {lista(criterios - faltan)}; sin test {lista(faltan)}.")
    # Los tests se vinculan por número de criterio, no por fase: con varias fases, un test_r3 de una
    # cubre el R3 de otra. Alcanza para un gate de nombres; la revisión del PR mira el resto.
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
