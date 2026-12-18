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
    r"^ {0,3}(?:#[ \t]+(?:(?:\*\*)?\d+[ \t]*[-–—.:][ \t]*)?(?:Fase[ \t]+)?"
    r"|(?:\*\*)?(?:Fase|(?P<historia>Historia(?:[ \t]+de[ \t]+origen)?))"
    r"(?:\*\*)?[ \t]*:(?:\*\*)?[ \t]*)"
    rf"(?:\*\*)?[ \t]*\[?(?P<clave>{CLAVE.pattern})",
    re.I,
)
TITULO_ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]|$)")
SUBRAYADO_SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
SEPARADOR_HORIZONTAL = re.compile(r"^ {0,3}(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$")
MARCADOR_LISTA = re.compile(r"^ {0,3}(?:[-+*]|(?P<numero>[0-9]{1,9})[.)])(?: {1,4}(?=\S)| *$)")
CITA_MARKDOWN = re.compile(r"^ {0,3}>")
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
            enlaces = list(dict.fromkeys(
                enlace for linea in lineas_markdown(m.group(0)) for enlace in LINK_SPEC.findall(linea)
            ))
            yield clave.group(0).upper(), m.group("marca").lower() == "x", enlaces, m.start("marca")


def sangrias_item(linea, base, sigue_parrafo):
    """Devuelve las sangrías de los ítems que empiezan en esta línea."""
    sangrias = []
    while marcador := MARCADOR_LISTA.match(linea[base:]):
        numero = marcador["numero"]
        if sigue_parrafo and numero and int(numero) != 1:
            break
        base += marcador.end()
        sangrias.append(base)
        sigue_parrafo = False
    return sangrias


def lineas_markdown(texto):
    """Omite bloques de código y comentarios sin unir líneas separadas."""
    cerca_abierta = ""
    comentario_abierto = False
    admite_codigo_indentado = True
    parrafo_abierto = False
    sangrias_lista = [0]
    item_vacio = False
    for linea in texto.splitlines():
        expandida = linea.expandtabs(4)
        sangria = len(expandida) - len(expandida.lstrip(" "))
        vacia = not expandida.strip()
        if cerca_abierta:
            base = sangrias_lista[-1]
            if vacia or sangria >= base:
                cierre = CERCA_MARKDOWN.match(expandida[base:])
                if cierre and cierre[1].startswith(cerca_abierta) and not cierre[2].strip():
                    cerca_abierta = ""
                yield ""
                continue
            # Al salir del ítem termina su bloque, incluso sin delimitador de cierre.
            cerca_abierta = ""
        # Un bloque indentado continúa entre líneas en blanco y no interrumpe un párrafo.
        if item_vacio and vacia:
            sangrias_lista.pop()
        item_vacio = False
        anterior = sangrias_lista[-1]
        if not comentario_abierto:
            if not vacia:
                while sangria < sangrias_lista[-1]:
                    sangrias_lista.pop()
            base = sangrias_lista[-1]
            contenido = expandida[base:]
            if admite_codigo_indentado and contenido.startswith("    "):
                yield ""
                continue
            nuevas = sangrias_item(expandida, base, parrafo_abierto and anterior == base)
            inicio = nuevas[-1] if nuevas else base
            cerca = CERCA_MARKDOWN.match(expandida[inicio:])
            if cerca and (cerca[1].startswith("~") or "`" not in cerca[2]):
                sangrias_lista.extend(nuevas)
                cerca_abierta = cerca[1]
                admite_codigo_indentado = True
                parrafo_abierto = False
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
        expandida = visible.expandtabs(4)
        base = sangrias_lista[-1]
        contenido = expandida[base:]
        cierra_setext = parrafo_abierto and anterior == sangrias_lista[-1] and SUBRAYADO_SETEXT.fullmatch(contenido)
        separador = SEPARADOR_HORIZONTAL.fullmatch(contenido)
        sigue_parrafo = parrafo_abierto and anterior == sangrias_lista[-1]
        if not (cierra_setext or separador):
            nuevas = sangrias_item(expandida, base, sigue_parrafo)
            if nuevas:
                sangrias_lista.extend(nuevas)
                contenido = expandida[nuevas[-1]:]
                item_vacio = not contenido.strip()
        termina_bloque = cierra_setext or separador or TITULO_ATX.match(contenido)
        admite_codigo_indentado = not contenido.strip() or bool(termina_bloque)
        parrafo_abierto = not admite_codigo_indentado and not CITA_MARKDOWN.match(contenido)
        yield visible


def fases_declaradas(spec):
    """Lee la identidad de fase en el encabezado anterior a la primera sección."""
    declaraciones = set()
    historias = set()
    texto = spec.read_text(encoding="utf-8-sig")
    for linea, siguiente in pairwise(chain(lineas_markdown(texto), ("",))):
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
    texto = "\n".join(lineas_markdown(spec.read_text(encoding="utf-8-sig")))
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
