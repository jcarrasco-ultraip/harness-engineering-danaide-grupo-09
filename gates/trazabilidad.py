"""Gate de trazabilidad: una fase tachada en el backlog tiene un test por criterio.

Uso: python gates/trazabilidad.py
Lee specs/backlog.md. Para cada fase tachada ([x]) busca su spec y exige un test test_r<n>_... por
cada criterio R<n>. También reconoce prefijos combinados como test_r7_r10_r11_....
Busca en tests/mda_<n>/ según la clave MDA-<n>; para MDA-1 incluye los archivos directos de tests/.
Si falta alguno, sale con 1: la casilla dice «terminado» y los tests no.
Las fases sin tachar no frenan: se informa su cobertura como aviso.

CI inspecciona funciones de módulo y métodos de clases Test* y unittest.TestCase.
La suite comprueba qué pruebas se ejecutan. La revisión comprueba qué cubre cada una.
"""
import ast
import os
import re
import sys
from collections import Counter
from itertools import accumulate
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_specs import LISTAS, bloques_del_spec, criterios, documento, texto_en_linea

BACKLOG = Path("specs/backlog.md")
TESTS = Path("tests")

MARCA_FASE = re.compile(r"^\ufeff?[ \t]*[-*][ \t]+\[(?P<marca>[ xX])\][ \t]+")
CLAVE = re.compile(r"(?<![\w-])MDA-\d+(?!\d)", re.I)
DECLARACION_FASE = re.compile(
    r"^ {0,3}(?:#[ \t]+(?:(?:\*\*)?\d+[ \t]*[-–—.:][ \t]*)?(?:Fase[ \t]+)?"
    r"|(?:\*\*)?(?:Fase|(?P<historia>Historia(?:[ \t]+de[ \t]+origen)?))"
    r"(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*)"
    rf"(?:\*\*)?[ \t]*\[?(?P<clave>{CLAVE.pattern})",
    re.I,
)
TEST_POR_NOMBRE = re.compile(r"test((?:_[rR]\d+)+)(?:_|$)")


def anotar(nivel, mensaje):
    """Anotación de GitHub Actions (aparece en el PR); en local, una línea legible."""
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::{nivel}::{mensaje}")
    else:
        print(f"[{nivel}] {mensaje}")


def items_de_listas(nodos):
    for nodo in nodos:
        if nodo.type == "list_item":
            yield nodo
        if nodo.type in LISTAS:
            yield from items_de_listas(nodo.children)


def fase_del_item(item, lineas):
    marca = MARCA_FASE.match(lineas[item.map[0]])
    if marca and item.children and item.children[0].type == "paragraph":
        titulo = texto_en_linea(item.children[0]).split("\n", 1)[0]
        if clave := CLAVE.search(titulo):
            return clave[0].upper(), marca
    return None


def enlaces_del_item(item, lineas):
    for bloque in item.children:
        if bloque.type in {"bullet_list", "ordered_list"}:
            for hijo in bloque.children:
                # Una fase anidada se valida por separado, con sus propios enlaces.
                if fase_del_item(hijo, lineas) is None:
                    yield from enlaces_del_item(hijo, lineas)
            continue
        if bloque.type not in {"paragraph", "heading"}:
            continue
        # El formato en línea comparte el flujo de tokens. El texto alternativo
        # de una imagen queda dentro del token de la imagen, fuera de este flujo.
        for token in bloque.children[0].token.children:
            if token.type != "link_open":
                continue
            try:
                destino = urlsplit(token.attrs["href"])
            except ValueError:
                continue
            ruta = unquote(destino.path)
            if not (destino.scheme or destino.netloc) and ruta.rsplit("/", 1)[-1] == "spec.md":
                yield ruta


def fases(backlog):
    # Los mapas de CommonMark indican líneas. El cierre necesita el índice
    # exacto de la marca en el Markdown original, incluso con saltos CRLF.
    lineas = re.split(r"(?<=\n)|(?<=\r)(?!\n)", backlog)
    posiciones = list(accumulate(map(len, lineas), initial=0))
    for item in items_de_listas(documento(backlog).children):
        if fase := fase_del_item(item, lineas):
            clave, marca = fase
            enlaces = list(dict.fromkeys(enlaces_del_item(item, lineas)))
            yield clave, marca["marca"].lower() == "x", enlaces, posiciones[item.map[0]] + marca.start("marca")


def fases_declaradas(spec):
    """Lee la identidad de fase en el encabezado anterior a la primera sección."""
    declaraciones = set()
    historias = set()
    for bloque in documento(spec.read_text(encoding="utf-8-sig")).children:
        if bloque.type == "heading" and bloque.tag != "h1":
            break
        if bloque.type not in {"heading", "paragraph"}:
            continue
        texto = texto_en_linea(bloque)
        if bloque.type == "heading":
            texto = f"# {texto}"
        for linea in texto.splitlines():
            declaracion = DECLARACION_FASE.match(linea)
            if declaracion:
                claves = historias if declaracion["historia"] else declaraciones
                claves.add(declaracion["clave"].upper())
    # La historia de origen identifica la fase cuando el título y el campo Fase no lo hacen.
    return declaraciones or historias


def spec_de(clave, enlaces):
    """Valida la fase del spec enlazado o busca un único spec cuando falta el enlace o su destino."""
    if len(enlaces) > 1:
        raise ValueError(f"{clave} tiene más de un enlace a spec.md en el backlog")
    problema_enlace = None
    if enlaces:
        ruta = (BACKLOG.parent / enlaces[0]).resolve()
        if ruta.is_file():
            try:
                declaraciones = fases_declaradas(ruta)
            except UnicodeDecodeError as exc:
                raise ValueError(f"{clave} enlaza {enlaces[0]}, que no está codificado en UTF-8") from exc
            if declaraciones == {clave}:
                return ruta
            ajenas = declaraciones - {clave}
            if ajenas:
                problema_enlace = f"{clave} enlaza {enlaces[0]}, que declara {', '.join(sorted(ajenas))}"
            else:
                problema_enlace = f"{clave} enlaza {enlaces[0]}, que no declara una fase"
    candidatos = []
    for spec in BACKLOG.parent.glob("*/spec.md"):
        try:
            declaraciones = fases_declaradas(spec)
        except UnicodeDecodeError:
            continue
        if declaraciones == {clave}:
            candidatos.append(spec)
    if problema_enlace:
        if len(candidatos) == 1:
            sugerencia = candidatos[0].relative_to(BACKLOG.parent).as_posix()
            problema_enlace += f". Revisá el enlace a {sugerencia}"
        raise ValueError(problema_enlace)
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
    nombres_unittest = set()
    nombres_testcase = set()
    for nodo in modulo.body:
        if isinstance(nodo, ast.Import):
            nombres_unittest.update(alias.asname or alias.name for alias in nodo.names if alias.name == "unittest")
        elif isinstance(nodo, ast.ImportFrom) and nodo.level == 0 and nodo.module in {"unittest", "unittest.case"}:
            nombres_testcase.update(alias.asname or alias.name for alias in nodo.names if alias.name == "TestCase")
        elif isinstance(nodo, tipos_funcion):
            yield None, nodo.name
        elif isinstance(nodo, ast.ClassDef):
            if any(es_testcase(base, nombres_unittest, nombres_testcase) for base in nodo.bases):
                nombres_testcase.add(nodo.name)
            if not (nodo.name.startswith("Test") or nodo.name in nombres_testcase):
                continue
            for metodo in nodo.body:
                if isinstance(metodo, tipos_funcion):
                    yield nodo.name, metodo.name


def es_testcase(base, nombres_unittest, nombres_testcase):
    if isinstance(base, ast.Name):
        return base.id in nombres_testcase
    return (
        isinstance(base, ast.Attribute)
        and base.attr == "TestCase"
        and isinstance(base.value, ast.Name)
        and base.value.id in nombres_unittest
    )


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
    bloques = bloques_del_spec(documento(spec.read_text(encoding="utf-8-sig")).children)
    numeros = Counter(numero for numero, _ in criterios(bloques))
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
