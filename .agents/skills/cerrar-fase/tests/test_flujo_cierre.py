"""Controles del estado de Git y del proyecto Compose sin acceder a Docker."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verificar_cierre as cierre  # noqa: E402


def commit(root, *args):
    subprocess.run(['git', '-c', 'user.name=Pruebas', '-c', 'user.email=test@example.org',
                    'commit', '-qm', 'Datos de prueba', *args], cwd=root, check=True)


@pytest.mark.parametrize('cambio', ['spec', 'commit', 'rama'])
def test_cambio_durante_la_suite_impide_marcar(tmp_path, monkeypatch, cambio):
    root = tmp_path / 'repo'
    root.mkdir()
    monkeypatch.chdir(root)
    subprocess.run(['git', 'init', '-qb', 'MDA-2-prueba'], check=True)
    spec = Path('specs/002/spec.md')
    spec.parent.mkdir(parents=True)
    spec.write_text('# MDA-2\n- **R1.** Uno\n', encoding='utf-8')
    backlog = Path('specs/backlog.md')
    antes = '- [ ] MDA-2 Ensayo\n'
    backlog.write_text(antes, encoding='utf-8')
    test = Path('tests/mda_2/test_demo.py')
    test.parent.mkdir(parents=True)
    test.write_text('def test_r1_ok(): pass\n', encoding='utf-8')
    subprocess.run(['git', 'add', '.'], check=True)
    commit(root)

    def suite(root, report):
        report.write_text(
            '<testsuite><testcase file="tests/mda_2/test_demo.py" '
            'classname="tests.mda_2.test_demo" name="test_r1_ok"/></testsuite>',
            encoding='utf-8',
        )
        if cambio == 'spec':
            spec.write_text('# MDA-2\n- **R2.** Otro\n', encoding='utf-8')
        elif cambio == 'commit':
            commit(root, '--allow-empty')
        else:
            subprocess.run(['git', 'switch', '-qc', 'MDA-3-otra'], check=True)
        return subprocess.CompletedProcess([], 0)

    monkeypatch.setattr(sys, 'argv', ['verificar_cierre.py', '--marcar'])
    error = io.StringIO()
    with patch.object(cierre, 'correr_suite', suite), contextlib.redirect_stderr(error):
        assert cierre.main() == 1
    assert 'cambió' in error.getvalue()
    assert backlog.read_text(encoding='utf-8') == antes


def test_compose_aislado_se_retira_aunque_falle_la_suite(tmp_path):
    (tmp_path / 'compose.yaml').touch()
    carpeta = tmp_path / 'cierre-fase-ejemplo'
    report = carpeta / 'pytest.xml'
    run_fallido = subprocess.CompletedProcess([], 1)
    down_correcto = subprocess.CompletedProcess([], 0)
    with patch.object(cierre.subprocess, 'run', side_effect=[run_fallido, down_correcto]) as run:
        assert cierre.correr_suite(tmp_path, report).returncode == 1

    comando_run, comando_down = (call.args[0] for call in run.call_args_list)
    prefijo = ['docker', 'compose', '--project-name', carpeta.name, '--profile', 'test']
    assert comando_run[:len(prefijo)] == prefijo
    assert f'{carpeta}:/tmp/cierre' in comando_run
    assert '--junitxml=/tmp/cierre/pytest.xml' in comando_run
    assert comando_down == [*prefijo, 'down']
