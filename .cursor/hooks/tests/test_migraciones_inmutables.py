import json
from io import StringIO
from pathlib import Path
import subprocess
import sys

import pytest


HOOKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOOKS))
import migraciones_inmutables as migraciones  # noqa: E402


PROTEGIDA = "migrations/versions/0001_initial_schema.py"
NUEVA = "migrations/versions/0003_new_schema.py"


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=tmp_path, check=True, capture_output=True, text=True,
        ).stdout.strip()

    git("init")
    archivo = tmp_path / PROTEGIDA
    archivo.parent.mkdir(parents=True)
    archivo.write_text("# migración integrada\n", encoding="utf-8")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
        "-c", "core.hooksPath=/dev/null", "commit", "-m", "Base sintética")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp_path


def evento(ruta, herramienta="Write"):
    return {"tool_name": herramienta, "tool_input": {"file_path": str(ruta)}}


def correr(repo, entrada):
    result = subprocess.run(
        [sys.executable, str(HOOKS / "migraciones_inmutables.py")],
        cwd=repo, input=entrada, capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("herramienta", ["Write", "Delete"])
def test_bloquea_edicion_y_eliminacion_de_migracion_integrada(repo, herramienta):
    salida = correr(repo, json.dumps(evento(PROTEGIDA, herramienta)))
    assert salida["permission"] == "deny"
    assert "creá una nueva migración" in salida["user_message"]


def test_permite_crear_y_editar_migracion_no_integrada(repo):
    assert migraciones.decidir(evento(NUEVA), repo)[0] == "allow"
    (repo / NUEVA).write_text("# trabajo pendiente\n", encoding="utf-8")
    assert migraciones.decidir(evento(NUEVA), repo)[0] == "allow"


def test_nueva_migracion_queda_protegida_cuando_se_actualiza_origin_main(repo):
    (repo / NUEVA).write_text("# nueva revisión\n", encoding="utf-8")
    subprocess.run(["git", "add", NUEVA], cwd=repo, check=True, capture_output=True)
    tree = subprocess.run(
        ["git", "write-tree"], cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()
    # Construye una referencia sintética sin tocar ramas del repositorio del equipo.
    commit = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "commit-tree", tree, "-m", "Nueva base sintética"],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(["git", "update-ref", "refs/remotes/origin/main", commit], cwd=repo, check=True)
    assert migraciones.decidir(evento(NUEVA), repo)[0] == "deny"


@pytest.mark.parametrize("ruta", [
    PROTEGIDA,
    "./" + PROTEGIDA,
    "migrations/versions/../versions/0001_initial_schema.py",
])
def test_normaliza_rutas_relativas(repo, ruta):
    assert migraciones.decidir(evento(ruta), repo)[0] == "deny"


def test_bloquea_ruta_absoluta(repo):
    assert migraciones.decidir(evento(repo / PROTEGIDA), repo)[0] == "deny"


def test_bloquea_acceso_por_enlace_simbolico(repo):
    (repo / "alias.py").symlink_to(repo / PROTEGIDA)
    assert migraciones.decidir(evento("alias.py"), repo)[0] == "deny"


def test_bloquea_ruta_integrada_aunque_ahora_sea_un_enlace(repo):
    archivo = repo / PROTEGIDA
    archivo.unlink()
    archivo.symlink_to(repo / "otro.py")
    assert migraciones.decidir(evento(PROTEGIDA), repo)[0] == "deny"


@pytest.mark.parametrize("origen,destino", [(PROTEGIDA, NUEVA), (NUEVA, PROTEGIDA)])
def test_bloquea_renombre_si_write_expone_ambas_rutas(repo, origen, destino):
    entrada = {"tool_input": {"old_path": origen, "new_path": destino}}
    assert migraciones.decidir(entrada, repo)[0] == "deny"


def test_bloquea_operacion_multiple_si_una_ruta_esta_protegida(repo):
    entrada = {"tool_input": {"files": [{"path": NUEVA}, {"path": PROTEGIDA}]}}
    assert migraciones.decidir(entrada, repo)[0] == "deny"


def test_permite_archivos_ajenos_sin_consultar_git(tmp_path, monkeypatch):
    def no_consultar(*args, **kwargs):
        pytest.fail("No debe consultar Git para archivos fuera de migraciones")

    monkeypatch.setattr(migraciones, "git", no_consultar)
    for ruta in ("README.md", "app/models.py", "migrations/env.py", "migrations/versions_extra/a.py"):
        assert migraciones.decidir(evento(ruta), tmp_path)[0] == "allow"


def test_falla_cerrado_sin_origin_main(repo):
    subprocess.run(
        ["git", "update-ref", "-d", "refs/remotes/origin/main"], cwd=repo, check=True,
    )
    assert correr(repo, json.dumps(evento(NUEVA)))["permission"] == "deny"
    assert correr(repo, json.dumps(evento("README.md")))["permission"] == "allow"


@pytest.mark.parametrize("ref_local", [
    "refs/heads/origin/main",
    "refs/tags/origin/main",
    "refs/tags/refs/remotes/origin/main",
])
@pytest.mark.parametrize("seguimiento_remoto", [True, False])
def test_consulta_la_ref_remota_aunque_haya_un_nombre_local_homonimo(repo, ref_local, seguimiento_remoto):
    arbol_vacio = subprocess.run(
        ["git", "mktree"], cwd=repo, input="", capture_output=True, check=True, text=True,
    ).stdout.strip()
    commit_local = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "commit-tree", arbol_vacio, "-m", "Referencia local sintética"],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()
    subprocess.run(["git", "update-ref", ref_local, commit_local], cwd=repo, check=True)
    if not seguimiento_remoto:
        subprocess.run(["git", "update-ref", "-d", "refs/remotes/origin/main"], cwd=repo, check=True)

    salida = correr(repo, json.dumps(evento(PROTEGIDA)))
    assert salida["permission"] == "deny"
    assert ("creá una nueva migración" in salida["user_message"]) == seguimiento_remoto
    assert correr(repo, json.dumps(evento(NUEVA)))["permission"] == ("allow" if seguimiento_remoto else "deny")


def test_falla_cerrado_fuera_de_un_repositorio(tmp_path):
    assert correr(tmp_path, json.dumps(evento(NUEVA)))["permission"] == "deny"


@pytest.mark.parametrize("paso", ["show-ref", "rev-parse", "ls-tree"])
@pytest.mark.parametrize("error", [OSError("Git no disponible"), subprocess.TimeoutExpired("git", 2),
                                   subprocess.CalledProcessError(128, "git")])
def test_falla_cerrado_ante_error_de_git(repo, monkeypatch, capsys, paso, error):
    ejecutar = migraciones.git

    def fallar(*args, **kwargs):
        if args[0] == paso:
            raise error
        return ejecutar(*args, **kwargs)

    monkeypatch.setattr(migraciones, "git", fallar)
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "stdin", StringIO(json.dumps(evento(NUEVA))))
    with pytest.raises(SystemExit) as salida:
        migraciones.main()
    assert salida.value.code == 0
    assert json.loads(capsys.readouterr().out)["permission"] == "deny"


@pytest.mark.parametrize("entrada", ["{roto", "{}", "null", '{"tool_input":{"file_path":""}}'])
def test_falla_cerrado_con_evento_invalido(repo, entrada):
    assert correr(repo, entrada)["permission"] == "deny"


def test_configura_solo_write_delete_con_fail_closed():
    config = json.loads((HOOKS.parent / "hooks.json").read_text(encoding="utf-8"))
    hook = next(h for h in config["hooks"]["preToolUse"] if "migraciones_inmutables.py" in h["command"])
    assert hook["matcher"] == "^(Write|Delete)$"
    assert hook["failClosed"] is True
