"""Gate de trazabilidad: una fase tachada en el backlog tiene un test por criterio.

Uso: python gates/trazabilidad.py
Lee specs/backlog.md. Para cada fase tachada ([x]) busca su spec y exige un test test_r<n>_... por
cada criterio R<n>. También reconoce prefijos combinados como test_r7_r10_r11_....
Busca en tests/mda_<n>/ según la clave MDA-<n>; para MDA-1 incluye los archivos directos de tests/.
Si falta alguno, sale con 1: la casilla dice «terminado» y los tests no.
Las fases sin tachar no frenan: se informa su cobertura como aviso.

CI inspecciona los nombres de funciones de módulo y métodos de clases Test*.
La suite comprueba qué pruebas se ejecutan. La revisión comprueba qué cubre cada una.
"""
import ast
import os
import re
import sys
from collections import Counter
from itertools import chain, pairwise
from pathlib import Path

BACKLOG = Path("specs/backlog.md")
TESTS = Path("tests")

FASE = re.compile(
    r"^[ \t]*[-*][ \t]+\[(?P<marca>[ xX])\][ \t]+(?P<titulo>.*)"
    # Absorbe líneas en blanco sólo si después continúa el mismo ítem.
    r"(?:\n(?:[ \t]*\n)*(?![ \t]*[-*][ \t]+\[[ xX]\])[ \t]+[^ \t\n].*)*",
    re.M,
)
CLAVE = re.compile(r"(?<![\w-])MDA-\d+(?!\d)", re.I)
DECLARACION_FASE = re.compile(
    r"^ {0,3}(?:#[ \t]+(?:(?:\*\*)?\d+[ \t]*[-–—.:][ \t]*)?"
    r"|(?:\*\*)?(?:Fase|(?P<historia>Historia(?:[ \t]+de[ \t]+origen)?))(?:\*\*)?[ \t]*:[ \t]*)"
    rf"(?:\*\*)?[ \t]*\[?(?P<clave>{CLAVE.pattern})",
    re.I,
)
TITULO_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
SUBRAYADO_SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
CERCA_MARKDOWN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CODIGO_O_COMENTARIO = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)|(?P<comienza><!--)")
LINK_SPEC = re.compile(r"\]\(([^)\n]*spec\.md)\)")
CRITERIO = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?R(\d+)(?:\*\*|\s*[.:)–—-])", re.M | re.I)
TEST_POR_NOMBRE = re.compile(r"test((?:_[rR]\d+)+)(?:_|$)")


def anotar(nivel, mensaje):
    """Anotación de GitHub Actions (aparece en el PR); en local, una línea legible."""
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::{nivel}::{mensaje}")
    else:
        print(f"[{nivel}] {mensaje}")


def fases(backlog):
    for m in FASE.finditer(backlog):
        clave = CLAVE.search(m.group("titulo"))
        if clave:
            enlaces = list(dict.fromkeys(LINK_SPEC.findall(m.group(0))))
            yield clave.group(0).upper(), m.group("marca").lower() == "x", enlaces, m.start("marca")


def lineas_markdown(spec):
    """Omite bloques de código y comentarios sin unir líneas separadas."""
    cerca_abierta = ""
    comentario_abierto = False
    admite_codigo_indentado = True
    for linea in spec.read_text(encoding="utf-8-sig").splitlines():
        cerca = CERCA_MARKDOWN.match(linea)
        if cerca_abierta:
            if cerca and cerca[1].startswith(cerca_abierta) and not cerca[2].strip():
                cerca_abierta = ""
            yield ""
            continue
        if cerca and not comentario_abierto and (cerca[1].startswith("~") or "`" not in cerca[2]):
            cerca_abierta = cerca[1]
            admite_codigo_indentado = True
            yield ""
            continue
        # Un bloque indentado continúa entre líneas en blanco y no interrumpe un párrafo.
        if admite_codigo_indentado and not comentario_abierto and linea.expandtabs(4).startswith("    "):
            yield ""
            continue

        visibles = []
        while linea:
            if comentario_abierto:
                _, separador, linea = linea.partition("-->")
                comentario_abierto = not separador
            else:
                inicio = next((m for m in CODIGO_O_COMENTARIO.finditer(linea) if m["comienza"]), None)
                if inicio is None:
                    visibles.append(linea)
                    break
                visibles.append(linea[:inicio.start()])
                linea = linea[inicio.end():]
                comentario_abierto = True
        visible = "".join(visibles)
        admite_codigo_indentado = not visible.strip() or bool(TITULO_ATX.match(visible))
        yield visible


def fases_declaradas(spec):
    """Lee la identidad de fase en el encabezado anterior a la primera sección."""
    declaraciones = set()
    historias = set()
    for linea, siguiente in pairwise(chain(lineas_markdown(spec), ("",))):
        titulo_atx = TITULO_ATX.match(linea)
        if titulo_atx:
            if len(titulo_atx[1]) > 1:
                break
        elif linea.strip() and (subrayado := SUBRAYADO_SETEXT.fullmatch(siguiente)):
            if subrayado[1].startswith("-"):
                break
            linea = f"# {linea.lstrip()}"
        declaracion = DECLARACION_FASE.match(linea)
        if declaracion:
            claves = historias if declaracion["historia"] else declaraciones
            claves.add(declaracion["clave"].upper())
    # La historia de origen identifica la fase cuando el título y el campo Fase no lo hacen.
    return declaraciones or historias


def spec_de(clave, enlaces):
    """Usa el enlace del backlog o busca un único encabezado con la clave de fase."""
    if len(enlaces) > 1:
        raise ValueError(f"{clave} tiene más de un enlace a spec.md en el backlog")
    if enlaces:
        ruta = (BACKLOG.parent / enlaces[0]).resolve()
        if ruta.is_file():
            try:
                ajenas = fases_declaradas(ruta) - {clave}
            except UnicodeDecodeError as exc:
                raise ValueError(f"{clave} enlaza {enlaces[0]}, que no está codificado en UTF-8") from exc
            if ajenas:
                raise ValueError(f"{clave} enlaza {enlaces[0]}, que declara {', '.join(sorted(ajenas))}")
            return ruta
    candidatos = []
    for spec in BACKLOG.parent.glob("*/spec.md"):
        try:
            declaraciones = fases_declaradas(spec)
        except UnicodeDecodeError:
            continue
        if declaraciones == {clave}:
            candidatos.append(spec)
    if len(candidatos) > 1:
        raise ValueError(f"se esperaba un spec de {clave}; encontrados: {len(candidatos)}")
    return next(iter(candidatos), None)


def archivos_de_tests(clave, carpeta=TESTS):
    numero_mda = clave.removeprefix("MDA-")
    yield from (carpeta / f"mda_{numero_mda}").rglob("test_*.py")
    if clave == "MDA-1":
        yield from carpeta.glob("test_*.py")


def tests_definidos(archivo):
    """Identifica cada test por su clase (si la tiene) y su nombre."""
    modulo = ast.parse(archivo.read_bytes(), filename=str(archivo))
    tipos_funcion = (ast.FunctionDef, ast.AsyncFunctionDef)
    for nodo in modulo.body:
        if isinstance(nodo, tipos_funcion):
            yield None, nodo.name
        elif isinstance(nodo, ast.ClassDef) and nodo.name.startswith("Test"):
            for metodo in nodo.body:
                if isinstance(metodo, tipos_funcion):
                    yield nodo.name, metodo.name


def criterios_del_test(nombre):
    prefijo = TEST_POR_NOMBRE.match(nombre)
    return {int(n) for n in re.findall(r"\d+", prefijo[1])} if prefijo else set()


def tests_por_criterio(clave):
    return {
        criterio
        for archivo in archivos_de_tests(clave)
        for _, nombre in tests_definidos(archivo)
        for criterio in criterios_del_test(nombre)
    }


def lista(numeros):
    return ", ".join(f"R{n}" for n in sorted(numeros)) or "ninguno"


def criterios_del_spec(spec):
    texto = "\n".join(lineas_markdown(spec))
    numeros = Counter(int(n) for n in CRITERIO.findall(texto))
    if not numeros:
        raise ValueError("no hay criterios R<n> válidos")
    repetidos = {numero for numero, veces in numeros.items() if veces > 1}
    if repetidos:
        raise ValueError(f"identificadores de criterio repetidos: {lista(repetidos)}")
    return set(numeros)


def main():
    if not BACKLOG.exists():
        print("Sin specs/backlog.md todavía: nada que verificar.")
        return 0
    rama = os.environ.get("GITHUB_HEAD_REF", "")
    fallas = 0
    for clave, tachada, enlaces, _ in fases(BACKLOG.read_text(encoding="utf-8", errors="ignore")):
        try:
            spec = spec_de(clave, enlaces)
        except ValueError as exc:
            anotar("error" if tachada else "notice", str(exc))
            fallas += tachada
            continue
        if spec is None:
            if tachada:
                anotar("error", f"{clave} está tachada pero no tiene spec en specs/*/spec.md.")
                fallas += 1
            continue
        try:
            criterios = criterios_del_spec(spec)
        except ValueError as exc:
            anotar("error" if tachada else "notice", f"{clave}: {exc}")
            fallas += tachada
            continue
        faltan = criterios - tests_por_criterio(clave)
        if tachada and faltan:
            anotar("error", f"{clave} está tachada y le faltan tests: {lista(faltan)}.")
            fallas += 1
        elif tachada:
            print(f"{clave}: tachada, {len(criterios)} criterios con test.")
        elif not faltan and clave.lower() in rama.lower():
            anotar("warning", f"{clave}: todos los criterios tienen test. "
                              "Marcá la casilla después del merge del PR de fase.")
        else:
            anotar("notice", f"{clave} (sin tachar): con test {lista(criterios - faltan)}; sin test {lista(faltan)}.")
    return 1 if fallas else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
