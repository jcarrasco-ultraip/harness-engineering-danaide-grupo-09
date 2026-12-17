import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trazabilidad  # noqa: E402

SPEC = """# MDA-1 — Tickets

- **R1.** When x, the system shall y.
- **R2.** When z, the system shall w.
"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)
    (tmp_path / "specs/001-tickets").mkdir(parents=True)
    (tmp_path / "specs/001-tickets/spec.md").write_text(SPEC, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    return tmp_path


def backlog(repo, marca):
    (repo / "specs/backlog.md").write_text(
        f"- [{marca}] [MDA-1](../README.md) Tickets → [spec](001-tickets/spec.md)\n"
        "- [ ] [MDA-2](../README.md) Asignar\n", encoding="utf-8")


def test_fase_tachada_sin_tests_frena(repo, capsys):
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text("def test_r1_crea():\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 1
    assert "R2" in capsys.readouterr().out


def test_fase_tachada_con_todos_los_tests_pasa(repo):
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text(
        "def test_r1_crea():\n    pass\n\ndef test_r2_otra():\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 0


@pytest.mark.parametrize("ejemplo", [
    "- Ejemplo de sintaxis\n  - ```markdown\n    R1. Ejemplo\n    ```\n",
    "- - ```markdown\n    R1. Ejemplo\n    ```\n",
    "1. - Ejemplo de sintaxis\n     ```markdown\n     R1. Ejemplo\n     ```\n",
    "1. Ejemplo de sintaxis\n    ```markdown\n    R3. Ejemplo\n   ```\n",
    "- ~~~markdown\n  R3. Ejemplo\n  ~~~\n",
    "1. Ejemplo de sintaxis\n    ```markdown\n    R3. Ejemplo\n",
])
def test_fase_tachada_ignora_cercas_en_listas(repo, ejemplo):
    spec = repo / "specs/001-tickets/spec.md"
    antes, despues = SPEC.split("- **R2.", maxsplit=1)
    spec.write_text(f"{antes}\n{ejemplo}\n- **R2.{despues}", encoding="utf-8")
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text("def test_r1_r2_tickets():\n    pass\n", encoding="utf-8")

    assert trazabilidad.criterios_del_spec(spec) == {1, 2}
    assert trazabilidad.main() == 0


@pytest.mark.parametrize(("criterios", "problema"), [
    ("", "no hay criterios R<n>"),
    ("- **R1.** Crear\n- **R1.** Avisar\n", "identificadores de criterio repetidos: R1"),
    ("- **R1.** Crear\n- **R01.** Avisar\n", "identificadores de criterio repetidos: R1"),
])
def test_gate_criterios_invalidos_solo_frenan_fase_tachada(repo, capsys, criterios, problema):
    (repo / "specs/001-tickets/spec.md").write_text(f"# MDA-1\n\n{criterios}", encoding="utf-8")
    (repo / "tests/test_tickets.py").write_text("def test_r1_crea():\n    pass\n", encoding="utf-8")

    for marca, codigo, nivel in (("x", 1, "error"), (" ", 0, "notice")):
        backlog(repo, marca)
        assert trazabilidad.main() == codigo
        assert f"[{nivel}] MDA-1: {problema}" in capsys.readouterr().out


@pytest.mark.parametrize("directorio_mda_1", ["tests", "tests/mda_1"])
def test_los_criterios_se_cubren_por_fase(repo, capsys, directorio_mda_1):
    (repo / "specs/002-asignaciones").mkdir()
    (repo / "specs/002-asignaciones/spec.md").write_text(
        "# MDA-2 — Asignaciones\n\n- **R1.** When x, the system shall y.\n", encoding="utf-8")
    (repo / "specs/backlog.md").write_text(
        "- [x] MDA-1 [spec](001-tickets/spec.md)\n"
        "- [x] MDA-2 [spec](002-asignaciones/spec.md)\n", encoding="utf-8")
    tests_mda_1 = repo / directorio_mda_1
    tests_mda_1.mkdir(exist_ok=True)
    (tests_mda_1 / "test_tickets.py").write_text(
        "def test_r1_r2_crea():\n    pass\n", encoding="utf-8")

    assert trazabilidad.main() == 1
    salida = capsys.readouterr().out
    assert "MDA-1: tachada, 2 criterios con test." in salida
    assert "MDA-2 está tachada y le faltan tests: R1." in salida

    tests_mda_2 = repo / "tests/mda_2/integracion"
    tests_mda_2.mkdir(parents=True)
    (tests_mda_2 / "test_asignaciones.py").write_text("def test_r1_asigna():\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 0


@pytest.mark.parametrize("definicion", [
    "def test_r1_r2_crea():",
    "async def test_r2_r1_consulta():",
    "def test_r1_r2():",
])
def test_fase_tachada_con_requisitos_combinados_pasa(repo, definicion):
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text(
        f"{definicion}\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 0


def test_reconoce_requisitos_de_varios_digitos(repo):
    (repo / "tests/test_tickets.py").write_text(
        "def test_r7_r10_r11_crea_ticket():\n    pass\n", encoding="utf-8")
    assert trazabilidad.tests_por_criterio("MDA-1") == {7, 10, 11}


def test_solo_cuenta_definiciones_en_ambitos_de_test(repo, capsys):
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text(
        'def auxiliar():\n    def test_r1_anidado():\n        pass\n'
        'class Datos:\n    def test_r1_metodo():\n        pass\n'
        'class TestTickets:\n    def test_r2_otra(self):\n        pass\n',
        encoding="utf-8",
    )

    assert trazabilidad.main() == 1
    assert "le faltan tests: R1." in capsys.readouterr().out


def test_requisitos_combinados_no_ocultan_un_requisito_faltante(repo, capsys):
    backlog(repo, "x")
    (repo / "tests/test_tickets.py").write_text(
        "def test_r1_r20_crea():\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 1
    assert "le faltan tests: R2." in capsys.readouterr().out


def test_no_cuenta_numeros_ni_requisitos_fuera_del_prefijo(repo):
    (repo / "tests/test_tickets.py").write_text(
        "def test_r1_crea_20_tickets_r2():\n    pass\n", encoding="utf-8")
    assert trazabilidad.tests_por_criterio("MDA-1") == {1}


def test_fase_sin_tachar_solo_avisa(repo, capsys):
    backlog(repo, " ")
    assert trazabilidad.main() == 0
    assert "sin test R1, R2" in capsys.readouterr().out


def test_avisa_si_falta_tachar_en_la_rama_de_la_fase(repo, capsys, monkeypatch):
    backlog(repo, " ")
    monkeypatch.setenv("GITHUB_HEAD_REF", "MDA-1-tickets")
    (repo / "tests/test_tickets.py").write_text(
        "def test_r1_crea():\n    pass\n\ndef test_r2_otra():\n    pass\n", encoding="utf-8")
    assert trazabilidad.main() == 0
    assert "Marcá la casilla después del merge del PR de fase." in capsys.readouterr().out


def test_spec_por_encabezado_sin_link(repo):
    (repo / "specs/backlog.md").write_text("- [x] MDA-1 Tickets\n", encoding="utf-8")
    assert trazabilidad.main() == 1


def test_sin_backlog_pasa(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert trazabilidad.main() == 0
