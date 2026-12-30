"""Verifica la fase. Con --marcar incluye el cierre en el backlog del PR.

Uso: python .agents/skills/cerrar-fase/verificar_cierre.py [--marcar]
Los tests acreditan criterios de su propia fase según las rutas y los prefijos del gate
de trazabilidad. La revisión humana sigue siendo necesaria para verificar su contenido.
"""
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


def consultar_github(repo, ruta):
    with urlopen(f'https://api.github.com/repos/{repo}/{ruta}', timeout=10) as respuesta:
        return json.load(respuesta)


def suite_aprobada_en_ci(root, branch, commit):
    """Reutiliza solo la regresión del PR abierto de esta rama contra main."""
    try:
        remoto = subprocess.check_output(
            ['git', 'remote', 'get-url', 'origin'], cwd=root, text=True, stderr=subprocess.DEVNULL,
        ).strip().removesuffix('.git')
        match = re.fullmatch(r'(?:https://|ssh://git@|git@)github\.com[:/]([\w.-]+/[\w.-]+)', remoto)
        if not match:
            return False
        repo = match[1]
        ruta = f'actions/workflows/gates.yml/runs?event=pull_request&head_sha={commit}&per_page=1'
        runs = consultar_github(repo, ruta)['workflow_runs']
        if not runs:
            return False
        run = runs[0]
        if not (
            run['event'] == 'pull_request' and run['path'] == '.github/workflows/gates.yml'
            and run['repository']['full_name'].lower() == repo.lower()
            and run['head_sha'] == commit and run['head_branch'] == branch
            and run['status'] == 'completed' and run['conclusion'] == 'success'
        ):
            return False

        # La CI de un PR corre sobre una combinación con la base. Exigimos que
        # esa base siga vigente y ya esté incluida en el checkout de la fase.
        enlace, = run['pull_requests']
        pr = consultar_github(repo, f"pulls/{enlace['number']}")
        head, base = pr['head'], pr['base']
        if not (
            pr['state'] == 'open' and head['ref'] == branch and base['ref'] == 'main'
            and head['repo']['full_name'].lower() == base['repo']['full_name'].lower() == repo.lower()
            and head['sha'] == enlace['head']['sha'] == commit
            and base['sha'] == enlace['base']['sha'] and re.fullmatch('[0-9a-f]{40}', base['sha'])
        ):
            return False
        if subprocess.run(['git', 'merge-base', '--is-ancestor', base['sha'], commit], cwd=root,
                          stderr=subprocess.DEVNULL, check=False).returncode:
            return False

        ruta = f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs"
        return any(
            job['name'] == 'Gates de MDA-1' and job['head_sha'] == commit
            and job['conclusion'] == 'success' and any(
                step['name'] == 'Ejecutar la suite completa sobre PostgreSQL limpio'
                and step['conclusion'] == 'success' for step in job['steps']
            )
            for job in consultar_github(repo, ruta)['jobs']
        )
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError, AttributeError):
        # Si no se puede acreditar la CI, la verificación completa sigue disponible.
        return False


def correr_suite(root, report, archivos=()):
    # xunit1 incluye la ruta relativa y el prefijo vacío estabiliza el nombre del módulo.
    pytest = ['-m', 'pytest', '-q', '--rootdir=.', '--junit-prefix=', '-o', 'junit_family=xunit1']
    if not (root / 'compose.yaml').is_file():  # Repositorios sintéticos de las pruebas del harness.
        return subprocess.run([sys.executable, *pytest, 'tests', f'--junitxml={report}'], cwd=root, check=False)

    seleccion = archivos or ('tests', '-n', '4', '--dist=worksteal')
    compose = ['docker', 'compose', '--project-name', report.parent.name, '--profile', 'test']
    try:
        return subprocess.run([
            *compose, 'run', '--build', '--rm', '-v', f'{report.parent}:/tmp/cierre',
            'test', 'python', *pytest, *seleccion, '--junitxml=/tmp/cierre/pytest.xml',
        ], cwd=root, check=False)
    finally:
        subprocess.run([*compose, 'down'], cwd=root, check=True)


def verificar_checkout(root):
    if subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True).strip():
        raise ValueError('se requiere una copia limpia')
    branch = subprocess.check_output(['git', 'branch', '--show-current'], cwd=root, text=True).strip()
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    return branch, commit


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--marcar', action='store_true', help='marcar la fase si pasan todos los controles')
    args = parser.parse_args()
    root = Path.cwd()
    try:
        branch, commit = verificar_checkout(root)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        return fail(f'no se pudo verificar la copia de trabajo ({exc})')
    key_match = CLAVE.search(branch)
    if not key_match:
        return fail('la rama actual no identifica una fase MDA-n')
    key = key_match.group().upper()
    backlog = root / BACKLOG
    if not backlog.is_file():
        return fail('falta specs/backlog.md')
    content = backlog.read_bytes().decode('utf-8')
    casillas = [(tachada, enlaces, marca) for clave, tachada, enlaces, marca in fases(content) if clave == key]
    if len(casillas) != 1:
        return fail(f'se esperaba una casilla de {key}; encontradas: {len(casillas)}')
    tachada, enlaces, marca = casillas[0]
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
    tests_fase = tests_de_fase(key, carpeta, root)
    con_nombre = set().union(*tests_fase.values()) & expected
    detalle = f'con test por nombre: {lista(con_nombre)}; sin test: {lista(expected - con_nombre)}'
    archivos = []
    if (root / 'compose.yaml').is_file() and suite_aprobada_en_ci(root, branch, commit):
        archivos = sorted(archivo.relative_to(root).as_posix() for archivo in archivos_de_tests(key, carpeta))
    if archivos:
        print(f'CI aprobada para {branch} en {commit}. Se ejecutan los tests de {key}.')
    else:
        print('Se ejecuta la suite completa localmente.')
    with tempfile.TemporaryDirectory(prefix='cierre-fase-') as tmp:
        report = Path(tmp) / 'pytest.xml'
        try:
            result = correr_suite(root, report, archivos)
        except (OSError, subprocess.CalledProcessError) as exc:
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
    if not backlog.is_file() or backlog.read_bytes().decode('utf-8') != content:
        return fail('specs/backlog.md cambió durante la verificación')
    try:
        if verificar_checkout(root) != (branch, commit):
            return fail('la rama o el commit cambió durante las pruebas')
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        return fail(f'cambió la copia de trabajo durante las pruebas ({exc})')
    if args.marcar and not tachada:
        backlog.write_text(content[:marca] + 'x' + content[marca + 1:], encoding='utf-8', newline='')
        print(f'{key}: backlog marcado.')
    print(f'{key}: pytest aprobado y un test aprobado por criterio. Revisar los tests antes del merge.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
