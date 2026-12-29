"""Registra una fase ya integrada en el main del fork. Ver SKILL.md."""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'gates'))
from trazabilidad import (  # noqa: E402
    BACKLOG,
    CLAVE,
    archivos_de_tests,
    criterios_del_spec,
    criterios_del_test,
    fases,
    lista,
    spec_de,
    tests_definidos,
)

CARPETA_TESTS = 'tests'


def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()


def consultar_pr(repo, numero):
    with urlopen(f'https://api.github.com/repos/{repo}/pulls/{numero}', timeout=15) as respuesta:
        return json.load(respuesta)


def verificar_merge(key, numero):
    remoto = git('remote', 'get-url', 'origin').removesuffix('.git')
    match = re.fullmatch(r'(?:https://|ssh://git@|git@)github\.com[:/]([\w.-]+/[\w.-]+)', remoto)
    if not match:
        raise ValueError('no se pudo identificar el fork de GitHub en origin')
    repo = match[1]
    pr = consultar_pr(repo, numero)
    if pr['merged'] is not True:
        raise ValueError(f'el PR #{numero} aún no se integró')
    if pr['base']['ref'] != 'main' or pr['base']['repo']['full_name'].lower() != repo.lower():
        raise ValueError(f'el destino del PR #{numero} debe ser main de {repo}')
    if not pr['head']['ref'].upper().startswith(key + '-'):
        raise ValueError(f'la rama del PR #{numero} no corresponde a {key}')
    sha = pr['merge_commit_sha']
    if not sha or not re.fullmatch('[0-9a-f]{40}', sha):
        raise ValueError(f'falta el commit de integración del PR #{numero}')
    integrado = subprocess.run(['git', 'merge-base', '--is-ancestor', sha, 'refs/remotes/origin/main'], check=False)
    if integrado.returncode:
        raise ValueError(f'origin/main no contiene el merge del PR #{numero}. Actualizá el fork local')


def verificar_checkout():
    head = git('rev-parse', 'HEAD')
    if head != git('rev-parse', 'refs/remotes/origin/main') or git('status', '--porcelain'):
        raise ValueError('se requiere una copia limpia en el commit de origin/main')
    return head


def compose(*args):
    subprocess.run(['docker', 'compose', '--project-name', 'mesa-ayuda-test', '--profile', 'test', *args],
                   check=True)


def ejecutar_suite(report):
    # xunit1 conserva el archivo y la clase para distinguir tests homónimos.
    try:
        compose('down')
        compose('build', 'test')
        compose('run', '--rm', '-v', f'{report.parent}:/tmp/cierre', 'test',
                'pytest', 'tests', '-q', '--rootdir=.', '--junit-prefix=', '-o', 'junit_family=xunit1',
                '--junitxml=/tmp/cierre/pytest.xml')
    finally:
        compose('down')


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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fase', required=True, type=str.upper, help='Clave de la fase, por ejemplo MDA-9')
    parser.add_argument('--pr', type=int, required=True, help='Número del PR de fase integrado')
    args = parser.parse_args(argv)
    key = args.fase
    if not CLAVE.fullmatch(key) or args.pr < 1:
        return fail('indicá una fase MDA-n y un número de PR positivo')
    root = Path.cwd()
    backlog = root / BACKLOG
    if not backlog.is_file():
        return fail('falta specs/backlog.md')
    content = backlog.read_bytes().decode('utf-8')
    casillas = [(tachada, enlaces, marca) for clave, tachada, enlaces, marca in fases(content) if clave == key]
    if len(casillas) != 1:
        return fail(f'se esperaba una casilla de {key}; encontradas: {len(casillas)}')
    tachada, enlaces, marca = casillas[0]
    if tachada:
        return fail(f'la casilla de {key} ya está marcada')
    try:
        spec = spec_de(key, enlaces)
        if spec is None:
            return fail(f'se esperaba un spec de {key}; encontrados: 0')
        expected = criterios_del_spec(spec)
    except ValueError as exc:
        return fail(str(exc))
    carpeta = root / CARPETA_TESTS
    if not carpeta.is_dir():
        return fail(f'falta la carpeta {CARPETA_TESTS}; criterios sin test: {lista(expected)}')
    try:
        commit = verificar_checkout()
        verificar_merge(key, args.pr)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as exc:
        return fail(f'no se pudo confirmar el merge de {key} ({exc})')
    tests_fase = tests_de_fase(key, carpeta, root)
    con_nombre = set().union(*tests_fase.values()) & expected
    detalle = f'con test por nombre: {lista(con_nombre)}; sin test: {lista(expected - con_nombre)}'
    with tempfile.TemporaryDirectory(prefix='cierre-fase-') as tmp:
        report = Path(tmp) / 'pytest.xml'
        try:
            ejecutar_suite(report)
        except (OSError, subprocess.CalledProcessError) as exc:
            return fail(f'los tests fallaron o no se pudo completar Docker Compose ({exc}). {detalle}')
        if not report.is_file():
            return fail(f'pytest no produjo el reporte. {detalle}')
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
    if not backlog.is_file() or backlog.read_bytes().decode('utf-8') != content:
        return fail('specs/backlog.md cambió durante la verificación')
    try:
        if verificar_checkout() != commit:
            return fail('el commit cambió durante las pruebas')
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        return fail(f'no se pudo validar la copia de trabajo tras las pruebas ({exc})')
    backlog.write_text(content[:marca] + 'x' + content[marca + 1:], encoding='utf-8', newline='')
    print(f'{key}: PR #{args.pr} integrado, suite y criterios aprobados. Revisá el diff del backlog.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
