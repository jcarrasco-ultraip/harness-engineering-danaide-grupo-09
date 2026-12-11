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
    assert "sigue sin tachar" in capsys.readouterr().out


def test_spec_por_encabezado_sin_link(repo):
    (repo / "specs/backlog.md").write_text("- [x] MDA-1 Tickets\n", encoding="utf-8")
    assert trazabilidad.main() == 1


def test_sin_backlog_pasa(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert trazabilidad.main() == 0
