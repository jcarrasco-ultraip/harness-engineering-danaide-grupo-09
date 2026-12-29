"""Pruebas del cierre: requieren pytest instalado en el Python activo."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'verificar_cierre.py'
GATE = SCRIPT.parents[3] / 'gates' / 'trazabilidad.py'
SPEC_CON_CODIGO_MULTILINEA = (
    '# MDA-2\n\n## Criterios\n\n- **R1.** Uno\n\n'
    'Ejemplo literal: `marca\ncon <!-- en el código`.\n\n- **R2.** Dos\n'
)


class CierreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='prueba-cierre-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(['git', 'init', '-q', '-b', 'MDA-2-prueba', str(self.root)], check=True)
        (self.root / '.gitignore').write_text('__pycache__/\n.pytest_cache/\n', encoding='utf-8')
        (self.root / 'specs' / '002').mkdir(parents=True)
        self.spec = self.root / 'specs' / '002' / 'spec.md'
        self.spec.write_text('# MDA-2\n- **R1.** Uno\n- **R2.** Dos\n', encoding='utf-8')
        self.backlog = self.root / 'specs' / 'backlog.md'
        self.backlog.write_text('- [ ] [MDA-2](x) Ensayo\n', encoding='utf-8')

    def escribir_tests(self, ruta, codigo):
        archivo = self.root / 'tests' / ruta
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_text(codigo, encoding='utf-8')

    def verificar(self, test_code, expected, marcar=True):
        if test_code is not None:
            self.escribir_tests('mda_2/test_demo.py', test_code)
        subprocess.run(['git', 'add', '.'], cwd=self.root, check=True)
        subprocess.run(['git', '-c', 'user.name=Pruebas', '-c', 'user.email=test@example.org',
                        'commit', '--allow-empty', '-qm', 'Datos de prueba'], cwd=self.root, check=True)
        args = ['--marcar'] if marcar else []
        result = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode == 0, expected, result.stderr.decode(errors='replace'))
        if marcar:
            self.assertEqual('[x]' in self.backlog.read_text(encoding='utf-8'), expected)
        return result.stderr.decode(errors='replace')

    def verificar_gate(self, expected):
        result = subprocess.run([sys.executable, str(GATE)], cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_sin_tests(self):
        self.verificar(None, False)

    def test_criterio_sin_test(self):
        self.verificar('def test_r1_ok(): assert True\n', False)

    def test_falla(self):
        self.verificar('def test_r1_ok(): assert True\ndef test_r2_error(): assert False\n', False)

    def test_regresion_de_otra_fase_impide_cerrar(self):
        self.escribir_tests('test_regresion.py', 'def test_regresion(): assert False\n')
        salida = self.verificar('def test_r1_r2_ok(): pass\n', False)
        self.assertIn('los tests fallaron', salida)

    def test_omitido(self):
        self.verificar('import pytest\ndef test_r1_ok(): assert True\n@pytest.mark.skip(reason="no")\ndef test_r2_skip(): pass\n', False)

    def test_por_defecto_verifica_sin_modificar_el_backlog(self):
        antes = self.backlog.read_bytes()
        self.verificar('def test_r1_r2_ok(): pass\n', True, marcar=False)
        self.assertEqual(self.backlog.read_bytes(), antes)

    def test_se_puede_revalidar_el_pr_con_la_casilla_marcada(self):
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        antes = self.backlog.read_bytes()
        self.verificar(None, True, marcar=False)
        self.verificar('def test_r1_r2_error(): assert False\n', False, marcar=False)
        self.assertEqual(self.backlog.read_bytes(), antes)

    def test_aprobados(self):
        self.verificar('def test_r1_ok(): assert True\ndef test_r2_ok(): assert True\n', True)

    def test_mda_1_no_acredita_mda_2(self):
        self.escribir_tests('test_legacy.py', 'def test_r1_ok(): pass\ndef test_r2_ok(): pass\n')
        self.escribir_tests('mda_1/test_primera_fase.py', 'def test_r1_r2_ok(): pass\n')
        salida = self.verificar(None, False)
        self.assertIn('sin test aprobado: R1, R2', salida)

    def test_mda_1_admite_tests_directos(self):
        subprocess.run(['git', 'symbolic-ref', 'HEAD', 'refs/heads/MDA-1-prueba'], cwd=self.root, check=True)
        self.spec.write_text('# MDA-1\n- **R1.** Uno\n- **R2.** Dos\n', encoding='utf-8')
        self.backlog.write_text('- [ ] [MDA-1](x) Ensayo\n', encoding='utf-8')
        self.escribir_tests('test_legacy.py', 'def test_r1_r2_ok(): pass\n')
        self.verificar(None, True)

    def test_aprobado_homonimo_de_otra_fase_no_acredita_el_omitido(self):
        (self.root / 'pytest.ini').write_text('[pytest]\naddopts = --import-mode=importlib\n', encoding='utf-8')
        self.escribir_tests('test_demo.py', 'def test_r1_ok(): pass\n')
        self.escribir_tests(
            'mda_2/test_demo.py',
            'import pytest\n@pytest.mark.skip(reason="no")\ndef test_r1_ok(): pass\n'
            'def test_r2_ok(): pass\n',
        )
        salida = self.verificar(None, False)
        self.assertIn('sin test aprobado: R1', salida)

    def test_aprobado_homonimo_fuera_del_ambito_del_gate_no_acredita_el_omitido(self):
        (self.root / 'pytest.ini').write_text('[pytest]\npython_classes = Test* CasoExterno\n', encoding='utf-8')
        salida = self.verificar(
            'import pytest\n'
            'class TestAsignacion:\n    @pytest.mark.skip(reason="no")\n    def test_r1_ok(self): pass\n'
            'class CasoExterno:\n    def test_r1_ok(self): pass\n'
            'def test_r2_ok(): pass\n',
            False,
        )
        self.assertIn('sin test aprobado: R1', salida)

    def test_unittest_aprobado_acredita_criterios_en_el_cierre_y_el_gate(self):
        self.verificar(
            'import unittest\n'
            'from unittest import TestCase as Caso\n'
            'class AsignacionTests(unittest.TestCase):\n    def test_r1_ok(self): pass\n'
            'class RespuestaTests(Caso):\n    def test_r2_ok(self): pass\n',
            True,
        )
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_unittest_omitido_no_acredita_el_criterio(self):
        salida = self.verificar(
            'import unittest as ut\n'
            'class AsignacionTests(ut.TestCase):\n'
            '    def test_r1_ok(self): pass\n'
            '    @ut.skip("pendiente")\n'
            '    def test_r2_ok(self): pass\n',
            False,
        )
        self.assertIn('sin test aprobado: R2', salida)

    def test_aprobado_combinado_parametrizado_coincide_con_el_gate(self):
        (self.root / 'pytest.ini').write_text(
            '[pytest]\njunit_family = xunit2\naddopts = --junit-prefix=ci\n', encoding='utf-8',
        )
        self.escribir_tests(
            'mda_2/integracion/test_demo.py',
            'import pytest\nclass TestAsignacion:\n    @pytest.mark.parametrize("valor", [1, 2])\n'
            '    def test_r1_r2(self, valor): assert valor > 0\n',
        )
        self.verificar(None, True)
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_el_spec_enlazado_de_la_fase_prevalece_sobre_otro_encabezado(self):
        self.spec.write_text(
            '# Asignación\n\n**Fase:** **MDA-2**\n\nDepende de MDA-1.\n\n## Contexto\n'
            'Un ejemplo de metadatos:\n```markdown\n**Fase:** MDA-1\n```\n'
            '\n## Criterios\n- **R1.** Uno\n- **R2.** Dos\n',
            encoding='utf-8',
        )
        alternativo = self.root / 'specs' / '003' / 'spec.md'
        alternativo.parent.mkdir()
        alternativo.write_text('# MDA-2\n- **R1.** Uno\n', encoding='utf-8')
        for separador in (' ', '\n  [Historia](../README.md) ·\n  ', '\n\n  '):
            with self.subTest(separador=separador):
                casilla = f'- [ ] **002 — MDA-2: Asignar.**{separador}[Spec](002/spec.md)\n'
                siguiente = '\n  - [ ] MDA-3 Otra fase\n    [Spec](003/spec.md)\n'
                self.backlog.write_text(casilla + siguiente, encoding='utf-8')
                self.assertIn('sin test aprobado: R2', self.verificar('def test_r1_ok(): pass\n', False))
                self.verificar('def test_r1_r2_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_ambos_ignoran_el_enlace_comentado_del_backlog(self):
        casilla = '- [ ] MDA-2 Ensayo [Spec](002/spec.md)\n'
        comentario = '  <!-- referencia anterior\n  [Spec](001/spec.md)\n  -->\n'
        self.backlog.write_text(casilla + comentario, encoding='utf-8')
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        self.assertEqual(self.backlog.read_text(encoding='utf-8'), casilla.replace('[ ]', '[x]') + comentario)
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_ambos_rechazan_dos_enlaces_activos_del_backlog(self):
        casilla = '- [ ] MDA-2 Ensayo [Spec](002/spec.md)\n  [Otro spec](001/spec.md)\n'
        self.backlog.write_text(casilla, encoding='utf-8')
        self.assertIn('más de un enlace', self.verificar('def test_r1_r2_ok(): pass\n', False))
        self.backlog.write_text(casilla.replace('[ ]', '[x]'), encoding='utf-8')
        self.assertIn('más de un enlace', self.verificar_gate(1))

    def test_ambos_validan_enlaces_en_negrita_y_sublistas(self):
        ajeno = self.root / 'specs' / '001' / 'spec.md'
        ajeno.parent.mkdir()
        ajeno.write_text('# MDA-1 — Crear\n\n- **R1.** Uno\n', encoding='utf-8')
        self.escribir_tests('mda_2/test_demo.py', 'def test_r1_r2_ok(): pass\n')
        esperado = 'MDA-2 enlaza 001/spec.md, que declara MDA-1'
        for formato in (' **[Spec]({ruta})**', '\n  - [Spec]({ruta})', '\n  - Referencias\n    - **[Spec]({ruta})**'):
            incorrecta = f'- [ ] MDA-2 Ensayo{formato.format(ruta="001/spec.md")}\n'
            with self.subTest(formato=formato, control='cierre'):
                self.backlog.write_text(incorrecta, encoding='utf-8')
                self.assertIn(esperado, self.verificar(None, False))
                self.assertEqual(self.backlog.read_text(encoding='utf-8'), incorrecta)
            with self.subTest(formato=formato, control='gate'):
                self.backlog.write_text(incorrecta.replace('[ ]', '[x]'), encoding='utf-8')
                self.assertIn(esperado, self.verificar_gate(1))
            with self.subTest(formato=formato, control='enlace correcto'):
                correcta = f'- [ ] MDA-2 Ensayo{formato.format(ruta="002/spec.md")}\n'
                self.backlog.write_text(correcta, encoding='utf-8')
                self.verificar(None, True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_enlaces_en_sublistas_respetan_el_limite_de_la_fase_hija(self):
        hija = self.root / 'specs' / '003' / 'spec.md'
        hija.parent.mkdir()
        hija.write_text('# MDA-3 — Cerrar\n\n- **R1.** Uno\n', encoding='utf-8')
        self.escribir_tests('mda_3/test_fase_hija.py', 'def test_r1_ok(): pass\n')
        contenido = (
            '- [ ] MDA-2 Ensayo\n'
            '  - Referencias\n'
            '    - **[Spec](002/spec.md)** ![Imagen con [Otro spec](001/spec.md)](vista.png)\n'
            '    - [x] MDA-3 Fase hija\n'
            '      - **[Spec](003/spec.md)**\n'
        )
        self.backlog.write_text(contenido, encoding='utf-8')
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        self.assertEqual(self.backlog.read_text(encoding='utf-8'), contenido.replace('[ ] MDA-2', '[x] MDA-2'))
        salida = self.verificar_gate(0)
        self.assertIn('MDA-2: tachada, 2 criterios con test.', salida)
        self.assertIn('MDA-3: tachada, 1 criterios con test.', salida)

    def test_ambos_rechazan_un_spec_enlazado_de_otra_fase(self):
        ajeno = self.root / 'specs' / '001' / 'spec.md'
        ajeno.parent.mkdir()
        self.escribir_tests('mda_2/test_demo.py', 'def test_r1_ok(): pass\n')
        for declaracion in (
            '# MDA-1 — Crear',
            '# Fase MDA-1 — Crear',
            '# **001 — MDA-1: Crear**',
            '# 001 — Crear\n\n**Fase:** **MDA-1**',
            '# 001 — Crear\n\n**Fase:** [MDA-1](../backlog.md).',
            '# 001 — Crear\n\n**Historia de origen:** [MDA-1](../../README.md).',
        ):
            ajeno.write_text(f'{declaracion}\n\n- **R1.** Uno\n', encoding='utf-8')
            for marca in (' ', 'x'):
                with self.subTest(declaracion=declaracion, marca=marca):
                    casilla = f'- [{marca}] MDA-2 Asignar [Spec](001/spec.md)\n'
                    self.backlog.write_text(casilla, encoding='utf-8')
                    if marca == ' ':
                        self.assertIn('001/spec.md, que declara MDA-1', self.verificar(None, False))
                        self.assertEqual(self.backlog.read_text(encoding='utf-8'), casilla)
                    else:
                        self.assertIn('001/spec.md, que declara MDA-1', self.verificar_gate(1))

    def test_ambos_rechazan_un_spec_enlazado_sin_identidad(self):
        ajeno = self.root / 'specs' / '001' / 'spec.md'
        ajeno.parent.mkdir()
        ajeno.write_text('# Crear tickets\n\n- **R1.** Crear\n', encoding='utf-8')
        self.escribir_tests('mda_2/test_demo.py', 'def test_r1_asignar(): pass\n')
        casilla = '- [ ] MDA-2 Asignar [Spec](001/spec.md)\n'
        diagnostico = 'MDA-2 enlaza 001/spec.md, que no declara una fase'
        sugerencia = 'Revisá el enlace a 002/spec.md'

        with self.subTest(control='cierre'):
            self.backlog.write_text(casilla, encoding='utf-8')
            salida = self.verificar(None, False)
            self.assertIn(diagnostico, salida)
            self.assertIn(sugerencia, salida)
            self.assertEqual(self.backlog.read_text(encoding='utf-8'), casilla)

        with self.subTest(control='gate'):
            self.backlog.write_text(casilla.replace('[ ]', '[x]'), encoding='utf-8')
            salida = self.verificar_gate(1)
            self.assertIn(diagnostico, salida)
            self.assertIn(sugerencia, salida)

        casilla_correcta = casilla.replace('001/spec.md', '002/spec.md')
        self.backlog.write_text(casilla_correcta, encoding='utf-8')
        self.assertIn('sin test aprobado: R2', self.verificar(None, False))
        self.backlog.write_text(casilla_correcta.replace('[ ]', '[x]'), encoding='utf-8')
        self.assertIn('le faltan tests: R2', self.verificar_gate(1))

    def test_ambos_rechazan_un_spec_sin_identidad_aunque_no_haya_alternativa(self):
        self.spec.write_text('# Asignar tickets\n\n- **R1.** Asignar\n', encoding='utf-8')
        casilla = '- [ ] MDA-2 Asignar [Spec](002/spec.md)\n'
        self.backlog.write_text(casilla, encoding='utf-8')
        diagnostico = 'MDA-2 enlaza 002/spec.md, que no declara una fase'
        self.assertIn(diagnostico, self.verificar('def test_r1_asignar(): pass\n', False))
        self.backlog.write_text(casilla.replace('[ ]', '[x]'), encoding='utf-8')
        self.assertIn(diagnostico, self.verificar_gate(1))

    def test_sin_enlace_ambos_rechazan_specs_ambiguos(self):
        alternativo = self.root / 'specs' / '003' / 'spec.md'
        alternativo.parent.mkdir()
        alternativo.write_text('# MDA-2\n- **R1.** Uno\n', encoding='utf-8')
        self.assertIn('encontrados: 2', self.verificar('def test_r1_r2_ok(): pass\n', False))
        self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
        self.assertIn('encontrados: 2', self.verificar_gate(1))

    def test_enlace_roto_admite_un_unico_encabezado(self):
        for encabezado in (
            '# MDA-2',
            '# 002 — Asignar\n\n**Historia de origen:** [MDA-1](../../README.md).\n\n'
            '**Acuerdos aplicables:** [Constitución](../../constitution.md).\n\n'
            '**Fase:** [MDA-2](../backlog.md).',
            '# 002 — Asignar\n\n**Historia de origen:** [MDA-2](../../README.md).',
        ):
            with self.subTest(encabezado=encabezado):
                self.spec.write_text(f'{encabezado}\n\n- **R1.** Uno\n- **R2.** Dos\n', encoding='utf-8')
                self.backlog.write_text('- [ ] MDA-2 Ensayo [Spec](inexistente/spec.md)\n', encoding='utf-8')
                self.verificar('def test_r1_r2_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_fallback_no_atribuye_a_la_fase_un_spec_que_solo_la_menciona(self):
        self.spec.write_text('# MDA-1 — Crear\n\nDepende de MDA-2.\n\n- **R1.** Uno\n', encoding='utf-8')
        for enlace in ('', ' [Spec](inexistente/spec.md)'):
            with self.subTest(enlace=enlace):
                self.backlog.write_text(f'- [ ] MDA-2 Ensayo{enlace}\n', encoding='utf-8')
                salida = self.verificar('def test_r1_ok(): pass\n', False)
                self.assertIn('se esperaba un spec de MDA-2; encontrados: 0', salida)
                self.backlog.write_text(f'- [x] MDA-2 Ensayo{enlace}\n', encoding='utf-8')
                self.assertIn('MDA-2 está tachada pero no tiene spec', self.verificar_gate(1))

    def test_fallback_ignora_metadatos_dentro_de_un_ejemplo(self):
        self.spec.write_text(
            '# Asignar\n\n```markdown\n**Fase:** MDA-1\n## Ejemplo\n```\n\n'
            '**Fase:** [MDA-2](../backlog.md).\n\n- **R1.** Uno\n- **R2.** Dos\n',
            encoding='utf-8',
        )
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_fallback_ignora_declaraciones_en_comentarios_y_secciones(self):
        for falso_encabezado in (
            '<!--\n**Fase:** MDA-2\n-->',
            'Contexto\n--------\n**Fase:** MDA-2',
        ):
            with self.subTest(encabezado=falso_encabezado):
                self.spec.write_text(f'# Ejemplo\n\n{falso_encabezado}\n\n- **R1.** Uno\n', encoding='utf-8')
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('encontrados: 0', self.verificar('def test_r1_ok(): pass\n', False))
                self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('MDA-2 está tachada pero no tiene spec', self.verificar_gate(1))

    def test_fallback_admite_titulo_setext_con_bom(self):
        self.spec.write_text('MDA-2 — Asignar\n================\n\n- **R1.** Uno\n', encoding='utf-8-sig')
        self.verificar('def test_r1_ok(): pass\n', True)
        self.assertIn('MDA-2: tachada, 1 criterios con test.', self.verificar_gate(0))

    def test_fallback_omite_un_spec_ajeno_que_no_es_utf8(self):
        ajeno = self.root / 'specs' / '001' / 'spec.md'
        ajeno.parent.mkdir()
        ajeno.write_bytes(b'# MDA-1\n\xff\n')
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_enlace_a_spec_que_no_es_utf8_identifica_el_error(self):
        self.spec.write_bytes(b'# MDA-2\n\xff\n')
        diagnostico = 'MDA-2 enlaza 002/spec.md, que no está codificado en UTF-8'
        self.backlog.write_text('- [ ] MDA-2 Ensayo [Spec](002/spec.md)\n', encoding='utf-8')
        self.assertIn(diagnostico, self.verificar('def test_r1_r2_ok(): pass\n', False))
        self.backlog.write_text('- [x] MDA-2 Ensayo [Spec](002/spec.md)\n', encoding='utf-8')
        self.assertIn(diagnostico, self.verificar_gate(1))

    def test_cierre_y_gate_ignoran_criterios_en_ejemplos_y_comentarios(self):
        for ejemplo in ('```markdown\n- **R2.** Ejemplo\n<!--\n```', '<!--\n- **R2.** Ejemplo\n```\n-->'):
            with self.subTest(ejemplo=ejemplo):
                self.spec.write_text(f'# MDA-2\n\n{ejemplo}\n\n- **R1.** Uno\n', encoding='utf-8')
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.verificar('def test_r1_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 1 criterios con test.', self.verificar_gate(0))

    def test_comienzo_de_comentario_en_codigo_en_linea_no_oculta_criterios(self):
        self.spec.write_text('# MDA-2\n\nEjemplo de sintaxis `<!--`.\n\n- **R1.** Uno\n', encoding='utf-8')
        self.verificar('def test_r1_ok(): pass\n', True)
        self.assertIn('MDA-2: tachada, 1 criterios con test.', self.verificar_gate(0))

    def test_codigo_multilinea_no_oculta_un_criterio_sin_test(self):
        self.spec.write_text(SPEC_CON_CODIGO_MULTILINEA, encoding='utf-8')
        self.escribir_tests('mda_2/test_demo.py', 'def test_r1_ok(): pass\n')
        with self.subTest(control='cierre'):
            self.assertIn('sin test aprobado: R2', self.verificar(None, False))
        with self.subTest(control='gate'):
            self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
            self.assertIn('le faltan tests: R2', self.verificar_gate(1))

    def test_markdown_valido_conserva_r2_y_excluye_ejemplos(self):
        for fragmento in (
            '### Sintaxis de `\nR2. Dos con `backticks`.\n',
            'El delimitador es \\<!--.\n\n- **R2.** Dos\n',
            '> ```html\n> <!-- Ejemplo\n> ```\n\n- **R2.** Dos\n',
        ):
            with self.subTest(fragmento=fragmento):
                self.spec.write_text(
                    f'# MDA-2\n\n- **R1.** Uno\n\n{fragmento}\n'
                    '~~~markdown\n- **R3.** Ejemplo\n~~~\n', encoding='utf-8',
                )
                casilla = '- [ ] MDA-2 Ensayo [Spec](002/spec.md)\n'
                self.backlog.write_text(casilla, encoding='utf-8')
                self.assertIn('sin test aprobado: R2', self.verificar('def test_r1_ok(): pass\n', False))
                self.backlog.write_text(casilla.replace('[ ]', '[x]'), encoding='utf-8')
                self.assertIn('le faltan tests: R2.', self.verificar_gate(1))
                self.backlog.write_text(casilla, encoding='utf-8')
                self.verificar('def test_r1_r2_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_cierre_y_gate_usan_solo_la_casilla_real_y_preservan_el_backlog(self):
        contenido = (
            '# Próximas fases\r\n\r\n```markdown\r\n- [x] MDA-9 Ejemplo\r\n```\r\n\r\n'
            '<!--\r\n- [x] MDA-8 Ejemplo\r\n- [ ] MDA-2 Ejemplo\r\n-->\r\n\r\n'
            '- [ ] MDA-2 Asignación `[Ejemplo](otro/spec.md)` [Spec][asignar]\r\n\r\n'
            '[asignar]: 002/spec.md\r\n'
        )
        self.backlog.write_bytes(contenido.encode('utf-8'))
        self.verificar('def test_r1_r2_ok(): pass\n', True)
        esperado = contenido.replace('[ ] MDA-2 Asignación', '[x] MDA-2 Asignación')
        self.assertEqual(self.backlog.read_bytes(), esperado.encode('utf-8'))
        self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_codigo_multilinea_conserva_ambos_criterios_aprobados(self):
        for prefijo, continuacion in (('', ''), ('> ', '> '), ('- ', '  ')):
            with self.subTest(prefijo=prefijo):
                spec = SPEC_CON_CODIGO_MULTILINEA.replace(
                    '\nEjemplo literal: `marca\ncon <!--',
                    f'\n{prefijo}Ejemplo literal: `marca\n{continuacion}con <!--',
                )
                self.spec.write_text(spec, encoding='utf-8')
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.verificar('def test_r1_ok(): pass\ndef test_r2_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_codigo_multilinea_no_acredita_criterios_de_ejemplo(self):
        for ejemplo in (
            '\n```markdown\n- **R3.** Ejemplo\n```\n',
            '\n<!--\n- **R3.** Ejemplo\n-->\n',
            '\nEjemplo literal: ``marca\nR3. Ejemplo con ` y <!--``.\n',
            '\nEjemplo literal: `marca\ncon <!-- literal` <!--\n    - **R3.** Ejemplo\n    -->\n',
            '\nUn backtick ` sin cerrar.\n<!--\n- **R3.** Ejemplo `\n-->\n',
        ):
            with self.subTest(ejemplo=ejemplo):
                self.spec.write_text(SPEC_CON_CODIGO_MULTILINEA + ejemplo, encoding='utf-8')
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.verificar('def test_r1_r2_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 2 criterios con test.', self.verificar_gate(0))

    def test_backticks_en_linea_no_ocultan_un_criterio_sin_test(self):
        self.spec.write_text(
            '# MDA-2\n\n- **R1.** Uno\n\n```HTTP 422``` es observable.\n\n- **R2.** Dos\n',
            encoding='utf-8',
        )
        self.assertIn('sin test aprobado: R2', self.verificar('def test_r1_ok(): pass\n', False))
        self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
        self.assertIn('le faltan tests: R2', self.verificar_gate(1))

    def test_codigo_indentado_no_acredita_criterios(self):
        for sangria in ('    ', '\t'):
            with self.subTest(sangria=sangria):
                self.spec.write_text(
                    f'# MDA-2\n\nEjemplo:\n\n{sangria}- **R1.** Uno\n\n{sangria}- **R2.** Dos\n',
                    encoding='utf-8',
                )
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('no hay criterios', self.verificar('def test_r1_r2_ok(): pass\n', False))
                self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('no hay criterios', self.verificar_gate(1))

    def test_codigo_indentado_despues_de_titulo_o_separador_no_acredita_criterios(self):
        for bloque, sangria in (
            ('Ejemplo\n-------', '    '),
            ('Ejemplo\n=======', '    '),
            ('- - -', '    '),
            ('- Pauta\n  ---', '      '),
            ('- Pauta\n```text\nEjemplo\n```', '    '),
            ('Párrafo\n2. Pauta\n', '    '),
            ('- Pauta\n-\n', '    '),
        ):
            with self.subTest(bloque=bloque, sangria=sangria):
                self.spec.write_text(
                    f'# MDA-2\n\n{bloque}\n{sangria}- **R1.** Solo un ejemplo\n', encoding='utf-8',
                )
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('no hay criterios', self.verificar('def test_r1_ok(): pass\n', False))
                self.backlog.write_text('- [x] MDA-2 Ensayo\n', encoding='utf-8')
                self.assertIn('no hay criterios', self.verificar_gate(1))

    def test_titulo_o_separador_dentro_de_lista_conserva_criterio_anidado(self):
        for bloque in (
            '- Pauta\n  ---', '- Pauta\n  - - -', '1. Pauta\n   =====', '- Pauta\n-',
            '> Pauta\n> =====\n\n- Sección',
        ):
            with self.subTest(bloque=bloque):
                self.spec.write_text(
                    f'# MDA-2\n\n{bloque}\n    - **R1.** El sistema debe guardar.\n', encoding='utf-8',
                )
                self.backlog.write_text('- [ ] MDA-2 Ensayo\n', encoding='utf-8')
                self.verificar('def test_r1_ok(): pass\n', True)
                self.assertIn('MDA-2: tachada, 1 criterios con test.', self.verificar_gate(0))

    def test_criterio_duplicado(self):
        for duplicado in ('R1', 'R01'):
            with self.subTest(duplicado=duplicado):
                self.spec.write_text(f'# MDA-2\n- **R1.** Uno\n- **{duplicado}.** Otro\n', encoding='utf-8')
                salida = self.verificar('def test_r1_ok(): assert True\n', False)
                self.assertIn('identificadores de criterio repetidos: R1', salida)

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
        with self.spec.open('a', encoding='utf-8') as spec:
            spec.write('- **R3.** Tres\n')
        self.escribir_tests('test_legacy.py', 'def test_r2_ok(): pass\n')
        salida = self.verificar(
            'import modulo_que_no_existe\ndef test_r1_r3_ok(): assert True\n', False,
        )
        self.assertIn('con test por nombre: R1, R3;', salida)
        self.assertIn('sin test: R2', salida)


if __name__ == '__main__':
    unittest.main()
