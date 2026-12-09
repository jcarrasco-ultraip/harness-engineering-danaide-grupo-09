"""Pruebas del cierre: requieren pytest instalado en el Python activo."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'verificar_cierre.py'


class CierreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='prueba-cierre-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(['git', 'init', '-q', '-b', 'MDA-2-prueba', str(self.root)], check=True)
        (self.root / 'specs' / '002').mkdir(parents=True)
        self.spec = self.root / 'specs' / '002' / 'spec.md'
        self.spec.write_text('# MDA-2\n- **R1.** Uno\n- **R2.** Dos\n', encoding='utf-8')
        self.backlog = self.root / 'specs' / 'backlog.md'
        self.backlog.write_text('- [ ] [MDA-2](x) Ensayo\n', encoding='utf-8')

    def verificar(self, test_code, expected):
        if test_code is not None:
            (self.root / 'tests').mkdir(exist_ok=True)
            (self.root / 'tests' / 'test_demo.py').write_text(test_code, encoding='utf-8')
        result = subprocess.run([sys.executable, str(SCRIPT)], cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode == 0, expected, result.stderr.decode(errors='replace'))
        self.assertEqual('[x]' in self.backlog.read_text(encoding='utf-8'), expected)
        return result.stderr.decode(errors='replace')

    def test_sin_tests(self):
        self.verificar(None, False)

    def test_criterio_sin_test(self):
        self.verificar('def test_r1_ok(): assert True\n', False)

    def test_falla(self):
        self.verificar('def test_r1_ok(): assert True\ndef test_r2_error(): assert False\n', False)

    def test_omitido(self):
        self.verificar('import pytest\ndef test_r1_ok(): assert True\n@pytest.mark.skip(reason="no")\ndef test_r2_skip(): pass\n', False)

    def test_aprobados(self):
        self.verificar('def test_r1_ok(): assert True\ndef test_r2_ok(): assert True\n', True)

    def test_criterio_duplicado(self):
        self.spec.write_text('# MDA-2\n- **R1.** Uno\n- **R1.** Otro\n', encoding='utf-8')
        self.verificar('def test_r1_ok(): assert True\n', False)

    def test_formatos_de_criterio(self):
        aprobados = 'def test_r1_ok(): assert True\ndef test_r2_ok(): assert True\n'
        formatos = [
            '- R1. Uno\n- R2. Dos\n',
            '- **R1. Creación:** uno\n- **R2. Consulta:** dos\n',
            '- **R1 — H4:** uno\n- **R2 — H5:** dos\n',
            'R1. Uno\nR2. Dos\n\nR1 corresponde a crear y R2 a consultar.\n',
        ]
        for formato in formatos:
            with self.subTest(formato=formato):
                self.spec.write_text('# MDA-2\n' + formato, encoding='utf-8')
                self.backlog.write_text('- [ ] [MDA-2](x) Ensayo\n', encoding='utf-8')
                self.verificar(aprobados, True)

    def test_sin_tests_lista_criterios(self):
        salida = self.verificar(None, False)
        self.assertIn('R1, R2', salida)

    def test_tests_que_no_corren_listan_criterios(self):
        salida = self.verificar('import modulo_que_no_existe\ndef test_r1_ok(): assert True\n', False)
        self.assertIn('con test por nombre: R1', salida)
        self.assertIn('sin test: R2', salida)


if __name__ == '__main__':
    unittest.main()
