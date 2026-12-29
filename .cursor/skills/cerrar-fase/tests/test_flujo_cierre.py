"""Controles del PR y del proyecto Compose, sin acceder a GitHub ni a Docker."""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verificar_cierre as cierre  # noqa: E402


class FlujoCierreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(contextlib.chdir(temp.name))
        self.git('init', '-q', '-b', 'main')
        self.git('remote', 'add', 'origin', 'git@github.com:grupo/fork.git')
        self.backlog = Path('specs/backlog.md')
        Path('specs/002').mkdir(parents=True)
        self.backlog.write_text('- [ ] MDA-2 Ensayo\n')
        Path('specs/002/spec.md').write_text('# MDA-2\n- **R1.** Uno\n')
        Path('tests/mda_2').mkdir(parents=True)
        Path('tests/mda_2/test_demo.py').write_text('def test_r1_ok(): pass\n')
        self.git('add', '.')
        self.git('config', 'user.name', 'Pruebas')
        self.git('config', 'user.email', 'test@example.org')
        self.git('commit', '-qm', 'fase')
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.pr = {
            'merged': True, 'merge_commit_sha': self.git('rev-parse', 'HEAD'),
            'base': {'ref': 'main', 'repo': {'full_name': 'grupo/fork'}},
            'head': {'ref': 'MDA-2-asignacion'},
        }
        self.consulta = self.enterContext(patch.object(cierre, 'consultar_pr', return_value=self.pr))
        self.docker = self.enterContext(patch.object(cierre, 'compose', side_effect=self.ejecutar))

    def git(self, *args):
        return subprocess.check_output(['git', *args], text=True).strip()

    def ejecutar(self, *args):
        if args[0] == 'run':
            volumen = args[args.index('-v') + 1]
            carpeta, destino = volumen.split(':')
            self.assertIn(f'--junitxml={destino}/pytest.xml', args)
            self.assertIn('test', args)
            (Path(carpeta) / 'pytest.xml').write_text(
                '<testsuite><testcase file="tests/mda_2/test_demo.py" '
                'classname="tests.mda_2.test_demo" name="test_r1_ok"/></testsuite>'
            )

    def verificar(self, exito=False):
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            codigo = cierre.main(['--fase', 'MDA-2', '--pr', '42'])
        self.assertEqual(codigo, 0 if exito else 1, error.getvalue())
        self.assertEqual(self.backlog.read_text(), '- [x] MDA-2 Ensayo\n' if exito else '- [ ] MDA-2 Ensayo\n')
        return error.getvalue()

    def test_pr_integrado_desde_main(self):
        self.verificar(exito=True)
        self.consulta.assert_called_once_with('grupo/fork', 42)
        self.assertEqual([c.args[0] for c in self.docker.call_args_list], ['down', 'build', 'run', 'down'])

    def test_rama_de_registro_admite_un_merge_anterior_a_la_punta_de_main(self):
        self.git('commit', '--allow-empty', '-qm', 'otro')
        self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')
        self.git('switch', '-qc', 'registro')
        self.verificar(exito=True)

    def test_cambios_durante_la_suite_impiden_registrar_el_cierre(self):
        def cambiar_spec(*args):
            self.ejecutar(*args)
            if args[0] == 'run':
                Path('specs/002/spec.md').write_text('# MDA-2\n- **R2.** Otro\n')

        self.docker.side_effect = cambiar_spec
        self.assertIn('copia limpia', self.verificar())

    def test_cambio_de_commit_durante_la_suite_invalida_el_reporte(self):
        def avanzar_main(*args):
            self.ejecutar(*args)
            if args[0] == 'run':
                self.git('commit', '--allow-empty', '-qm', 'cambio')
                self.git('update-ref', 'refs/remotes/origin/main', 'HEAD')

        self.docker.side_effect = avanzar_main
        self.verificar()

    def test_pr_sin_merge_o_ajeno_no_ejecuta_compose(self):
        for cambio in (
            {'merged': False}, {'head': {'ref': 'MDA-20-distinta'}},
            {'base': {'ref': 'MDA-2-asignacion', 'repo': {'full_name': 'grupo/fork'}}},
            {'base': {'ref': 'main', 'repo': {'full_name': 'otro/repo'}}},
            {'merge_commit_sha': 'a' * 40}, {'merge_commit_sha': None},
        ):
            with self.subTest(cambio=cambio):
                self.consulta.return_value = self.pr | cambio
                self.verificar()
                self.docker.assert_not_called()

    def test_github_inaccesible_no_marca(self):
        self.consulta.side_effect = OSError('sin conexión')
        self.verificar()
        self.docker.assert_not_called()

    def test_rama_sin_integrar_no_marca(self):
        self.git('switch', '-qc', 'MDA-2-asignacion')
        self.git('commit', '--allow-empty', '-qm', 'otro')
        self.verificar()
        self.docker.assert_not_called()

    def test_sin_argumentos_no_marca_aunque_la_rama_identifique_la_fase(self):
        self.git('switch', '-qc', 'MDA-2-asignacion')
        resultado = subprocess.run([sys.executable, cierre.__file__], capture_output=True)
        self.assertNotEqual(resultado.returncode, 0)
        self.assertEqual(self.backlog.read_text(), '- [ ] MDA-2 Ensayo\n')

    def test_fallo_de_compose_limpia_y_no_marca(self):
        for paso in ('build', 'run', 'down final'):
            with self.subTest(paso=paso):
                self.docker.reset_mock()

                def fallar(*args):
                    if args[0] == paso or (paso == 'down final' and self.docker.call_count == 4):
                        raise subprocess.CalledProcessError(1, args)
                    self.ejecutar(*args)

                self.docker.side_effect = fallar
                self.verificar()
                self.assertEqual(self.docker.call_args.args, ('down',))

    def test_reporte_ausente_no_marca(self):
        self.docker.side_effect = None
        self.verificar()
