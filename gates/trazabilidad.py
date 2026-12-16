"""Gate de trazabilidad: una fase tachada en el backlog tiene un test por criterio.

Uso: python gates/trazabilidad.py
Lee specs/backlog.md. Para cada fase tachada ([x]) busca su spec y exige un test test_r<n>_... por
cada criterio R<n>. También reconoce prefijos combinados como test_r7_r10_r11_....
Busca en tests/mda_<n>/ según la clave MDA-<n>; para MDA-1 incluye los archivos directos de tests/.
Si falta alguno, sale con 1: la casilla dice «terminado» y los tests no.
Las fases sin tachar no frenan: se informa su cobertura como aviso.

CI verifica los nombres de los tests. La revisión del PR comprueba que cada test cubra su criterio.
"""
import os
import re
import sys
from pathlib import Path

BACKLOG = Path("specs/backlog.md")
TESTS = Path("tests")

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


def tests_por_criterio(clave):
    numero_mda = clave.removeprefix("MDA-")
    archivos = list((TESTS / f"mda_{numero_mda}").rglob("test_*.py"))
    if clave == "MDA-1":
        archivos.extend(TESTS.glob("test_*.py"))

    cubiertos = set()
    for archivo in archivos:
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
        faltan = criterios - tests_por_criterio(clave)
        if tachada and faltan:
            anotar("error", f"{clave} está tachada y le faltan tests: {lista(faltan)}.")
            fallas += 1
        elif tachada:
            print(f"{clave}: tachada, {len(criterios)} criterios con test.")
        elif criterios and not faltan and clave.lower() in rama.lower():
            anotar("warning", f"{clave}: todos los criterios tienen test. "
                              "Marcá la casilla después del merge del PR de fase.")
        elif criterios:
            anotar("notice", f"{clave} (sin tachar): con test {lista(criterios - faltan)}; sin test {lista(faltan)}.")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
