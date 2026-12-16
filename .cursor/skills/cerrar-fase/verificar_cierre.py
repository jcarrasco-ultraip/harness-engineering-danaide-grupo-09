"""Verifica la fase y marca el backlog solo si cada criterio tiene un test aprobado.

Uso: python .cursor/skills/cerrar-fase/verificar_cierre.py
Los tests acreditan criterios de su propia fase según las rutas y los prefijos del gate
de trazabilidad. La revisión humana sigue siendo necesaria para verificar su contenido.

Ajustar al repo del grupo: COMANDO_TESTS (abajo). Si pytest no corre o falla, el verificador
igual lista qué criterios tienen un test con su nombre y cuáles no, y no marca nada.
"""
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'gates'))
from trazabilidad import (  # noqa: E402
    BACKLOG,
    CLAVE,
    CRITERIO,
    archivos_de_tests,
    criterios_del_test,
    fases,
    lista,
    spec_de,
    tests_definidos,
)

# Comando de la suite completa. El verificador le agrega las opciones del reporte al final.
# Con Docker, por ejemplo: ['docker', 'compose', 'run', '--rm', '-v', '{tmp}:/tmp/cierre', 'api',
# 'pytest', 'tests', '-q'] y REPORTE_EN_CONTENEDOR = '/tmp/cierre/pytest.xml'.
COMANDO_TESTS = [sys.executable, '-m', 'pytest', 'tests', '-q']
CARPETA_TESTS = 'tests'
REPORTE_EN_CONTENEDOR = None  # ruta del reporte vista desde el comando, si no corre local


def fail(message):
    print(f"NO SE CIERRA: {message}", file=sys.stderr)
    return 1


def tests_de_fase(key, carpeta, root):
    encontrados = {}
    for archivo in archivos_de_tests(key, carpeta):
        ruta = archivo.relative_to(root)
        modulo = '.'.join(ruta.with_suffix('').parts)
        try:
            for clase, nombre in tests_definidos(archivo):
                classname = f'{modulo}.{clase}' if clase else modulo
                encontrados[ruta, classname, nombre] = criterios_del_test(nombre)
        except SyntaxError:
            # Pytest informará el error al recolectar la suite.
            continue
    return encontrados


def main():
    root = Path.cwd()
    branch = subprocess.run(['git', 'branch', '--show-current'], cwd=root, text=True,
                            capture_output=True, check=False)
    key_match = CLAVE.search(branch.stdout)
    if branch.returncode or not key_match:
        return fail('la rama actual no identifica una fase MDA-n')
    key = key_match.group().upper()
    backlog = root / BACKLOG
    if not backlog.is_file():
        return fail('falta specs/backlog.md')
    content = backlog.read_text(encoding='utf-8')
    casillas = [(tachada, enlaces, marca) for clave, tachada, enlaces, marca in fases(content) if clave == key]
    if len(casillas) != 1:
        return fail(f'se esperaba una casilla de {key}; encontradas: {len(casillas)}')
    tachada, enlaces, marca = casillas[0]
    if tachada:
        return fail(f'la casilla de {key} ya está marcada')
    try:
        spec = spec_de(key, enlaces)
    except ValueError as exc:
        return fail(str(exc))
    if spec is None:
        return fail(f'se esperaba un spec de {key}; encontrados: 0')
    numbers = CRITERIO.findall(spec.read_text(encoding='utf-8'))
    if not numbers or len(numbers) != len(set(numbers)):
        return fail('no hay criterios R<n> válidos o hay identificadores repetidos')
    expected = {int(n) for n in numbers}
    carpeta = root / CARPETA_TESTS
    if not carpeta.is_dir():
        return fail(f'falta la carpeta {CARPETA_TESTS}; criterios sin test: {lista(expected)}')
    tests_fase = tests_de_fase(key, carpeta, root)
    con_nombre = set().union(*tests_fase.values()) & expected
    detalle = f'con test por nombre: {lista(con_nombre)}; sin test: {lista(expected - con_nombre)}'
    with tempfile.TemporaryDirectory(prefix='cierre-fase-') as tmp:
        report = Path(tmp) / 'pytest.xml'
        destino = REPORTE_EN_CONTENEDOR or str(report)
        # xunit1 incluye «file» relativo al repo. «classname» identifica el módulo y,
        # cuando corresponde, la clase. El prefijo vacío mantiene ese formato estable.
        comando = [parte.replace('{tmp}', tmp) for parte in COMANDO_TESTS] + [
            '--rootdir=.', '--junit-prefix=', '-o', 'junit_family=xunit1', f'--junitxml={destino}',
        ]
        try:
            result = subprocess.run(comando, cwd=root, check=False)
        except OSError as exc:
            return fail(f'no se pudo correr los tests ({exc}). Sin correr: {detalle}')
        if result.returncode != 0 or not report.is_file():
            return fail(f'los tests fallaron o no produjeron reporte (código {result.returncode}). '
                        f'Sin correr: {detalle}')
        try:
            document = ET.parse(report)
        except (ET.ParseError, OSError) as exc:
            return fail(f'reporte de pytest inválido: {exc}')
        passed = set()
        for case in document.iter('testcase'):
            archivo = Path(case.get('file', ''))
            nombre = case.get('name', '').partition('[')[0]
            criterios = tests_fase.get((archivo, case.get('classname', ''), nombre))
            if criterios and not any(
                case.find(tag) is not None for tag in ('failure', 'error', 'skipped')
            ):
                passed.update(criterios)
        missing = expected - passed
        if missing:
            return fail(f'sin test aprobado: {lista(missing)}')
    if not backlog.is_file() or backlog.read_text(encoding='utf-8') != content:
        return fail('specs/backlog.md cambió durante la verificación')
    backlog.write_text(content[:marca] + 'x' + content[marca + 1:], encoding='utf-8', newline='')
    print(f'{key}: pytest aprobado y un test aprobado por criterio; backlog marcado. Revisar los tests antes del PR.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
