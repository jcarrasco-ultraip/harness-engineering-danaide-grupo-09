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


@pytest.fixture
def repo_fase(tmp_path, monkeypatch):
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

    return root


@pytest.mark.parametrize('cambio', ['spec', 'commit', 'rama'])
def test_cambio_durante_la_suite_impide_marcar(repo_fase, monkeypatch, cambio):
    spec = repo_fase / 'specs/002/spec.md'
    backlog = repo_fase / 'specs/backlog.md'
    antes = backlog.read_text(encoding='utf-8')

    def suite(root, report, archivos):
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


@pytest.mark.parametrize('archivos', [[], ['tests/mda_2/test_demo.py']], ids=['completa', 'fase'])
def test_compose_aislado_se_retira_aunque_falle_la_suite(tmp_path, archivos):
    (tmp_path / 'compose.yaml').touch()
    carpeta = tmp_path / 'cierre-fase-ejemplo'
    report = carpeta / 'pytest.xml'
    run_fallido = subprocess.CompletedProcess([], 1)
    down_correcto = subprocess.CompletedProcess([], 0)
    with patch.object(cierre.subprocess, 'run', side_effect=[run_fallido, down_correcto]) as run:
        assert cierre.correr_suite(tmp_path, report, archivos).returncode == 1

    comando_run, comando_down = (call.args[0] for call in run.call_args_list)
    prefijo = ['docker', 'compose', '--project-name', carpeta.name, '--profile', 'test']
    assert comando_run[:len(prefijo)] == prefijo
    assert f'{carpeta}:/tmp/cierre' in comando_run
    assert '--junitxml=/tmp/cierre/pytest.xml' in comando_run
    if archivos:
        assert archivos[0] in comando_run and 'tests' not in comando_run
    else:
        assert 'tests' in comando_run and '--dist=worksteal' in comando_run
        assert comando_run[comando_run.index('-n') + 1] == '4'
    assert comando_down == [*prefijo, 'down']


@pytest.fixture
def evidencia_ci(repo_fase):
    subprocess.run(['git', 'remote', 'add', 'origin', 'git@github.com:grupo/fork.git'], check=True)
    _, base = cierre.verificar_checkout(repo_fase)
    Path('compose.yaml').touch()
    subprocess.run(['git', 'add', 'compose.yaml'], check=True)
    commit(repo_fase)
    rama, sha = cierre.verificar_checkout(repo_fase)
    repo = {'full_name': 'grupo/fork'}
    pr = {
        'state': 'open', 'head': {'ref': rama, 'sha': sha, 'repo': repo},
        'base': {'ref': 'main', 'sha': base, 'repo': repo},
    }
    run = {
        'id': 73, 'run_attempt': 2, 'head_sha': sha, 'head_branch': rama, 'event': 'pull_request',
        'repository': repo, 'path': '.github/workflows/gates.yml', 'status': 'completed',
        'conclusion': 'success', 'pull_requests': [{'number': 42, 'head': {'sha': sha}, 'base': {'sha': base}}],
    }
    job = {
        'name': 'Gates de MDA-1', 'head_sha': sha, 'conclusion': 'success',
        'steps': [{'name': 'Ejecutar la suite completa sobre PostgreSQL limpio', 'conclusion': 'success'}],
    }
    return run, pr, job


@pytest.mark.parametrize('marcar', [False, True])
def test_ci_del_pr_solo_repite_la_fase_y_respeta_marcar(evidencia_ci, monkeypatch, marcar):
    run, pr, job = evidencia_ci
    monkeypatch.setattr(sys, 'argv', ['verificar_cierre.py'] + (['--marcar'] if marcar else []))

    def suite(root, report, archivos):
        assert archivos == ['tests/mda_2/test_demo.py']
        report.write_text(
            '<testsuite><testcase file="tests/mda_2/test_demo.py" '
            'classname="tests.mda_2.test_demo" name="test_r1_ok"/></testsuite>', encoding='utf-8',
        )
        return subprocess.CompletedProcess([], 0)

    respuestas = [{'workflow_runs': [run]}, pr, {'jobs': [job]}]
    with patch.object(cierre, 'consultar_github', side_effect=respuestas) as github, patch.object(
        cierre, 'correr_suite', suite,
    ):
        assert cierre.main() == 0
    github.assert_called_with('grupo/fork', 'actions/runs/73/attempts/2/jobs')
    assert Path('specs/backlog.md').read_text(encoding='utf-8') == (
        '- [x] MDA-2 Ensayo\n' if marcar else '- [ ] MDA-2 Ensayo\n'
    )


def test_evidencia_ajena_incompleta_o_inaccesible_exige_regresion(repo_fase, evidencia_ci, subtests):
    run, pr, job = evidencia_ci
    rama, sha = cierre.verificar_checkout(repo_fase)
    for motivo, respuestas in (
        ('sin conexión', OSError('sin conexión')),
        ('sin corrida', [{'workflow_runs': []}]),
        ('push a main', [{'workflow_runs': [run | {'event': 'push', 'head_branch': 'main'}]}]),
        ('otro commit', [{'workflow_runs': [run | {'head_sha': 'b' * 40}]}]),
        ('CI fallida', [{'workflow_runs': [run | {'conclusion': 'failure'}]}]),
        ('PR cerrado', [{'workflow_runs': [run]}, pr | {'state': 'closed'}]),
        ('base provisional', [{'workflow_runs': [run]}, pr | {'base': pr['base'] | {'ref': 'otra'}}]),
        ('main avanzó', [{'workflow_runs': [run]}, pr | {'base': pr['base'] | {'sha': 'c' * 40}}]),
        ('sin paso de suite', [{'workflow_runs': [run]}, pr, {'jobs': [job | {'steps': []}]}]),
    ):
        with subtests.test(motivo=motivo), patch.object(cierre, 'consultar_github', side_effect=respuestas):
            assert not cierre.suite_aprobada_en_ci(repo_fase, rama, sha)
