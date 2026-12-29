import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


@pytest.mark.parametrize("tool,command,blocked", [
    ("Bash", "git push origin HEAD:main", True),
    ("Bash", "git -C . push origin HEAD:main", True),
    ("Bash", "git push -u origin HEAD:feature", False),
    ("Bash", "git -C . push origin feature", False),
    ("Bash", "git -C ./ push origin HEAD:feature", True),
    ("Bash", "git -C . status", False),
    ("Bash", "git push origin HEAD:feature && git -C ../otro push origin HEAD:feature", True),
    ("Bash", "pwsh -Command 'git push origin HEAD:feature'", True),
    ("Bash", "cat .npmrc; git status", True),
    ("Bash", "cat .pypirc|wc -l", True),
    ("Bash", "cat <.netrc", True),
    ("Bash", 'cat "dir con espacios/server.pem"&&git status', True),
    ("Bash", r"Get-Content .\certs\server.key; git status", True),
    ("Bash", "cat .npmrc.example; git status", False),
    ("Bash", 'cat "a;b.txt" | wc -l', False),
    ("Bash", "cat secrets/token", True),
    ("Bash", 'cat "secrets/token # ejemplo"', True),
    ("Bash", "git status", False),
    ("Bash", 'git status # "comentario', False),
    ("apply_patch", "*** Begin Patch\n*** Update File: app/main.py\n*** End Patch", True),
    ("apply_patch", "*** Begin Patch\n*** Add File: docs/a.md\n*** End Patch", False),
    ("apply_patch", "*** Begin Patch\n*** Delete File: .env\n*** End Patch", True),
    ("apply_patch", "inválido", True),
])
def test_codex(tmp_path, tool, command, blocked):
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    script = Path(__file__).resolve().parents[1] / "pre_tool_use.py"
    event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(tmp_path)}
    result = subprocess.run([sys.executable, str(script)], cwd=tmp_path, input=json.dumps(event),
                            capture_output=True, text=True, check=True)
    output = json.loads(result.stdout)
    if blocked:
        assert output["hookSpecificOutput"]["permissionDecision"] == "deny"
    else:
        assert output == {}


@pytest.mark.skipif(not shutil.which("codex"), reason="Requiere la CLI de Codex")
@pytest.mark.parametrize("args", [["git", "push"], ["git", "-C", ".", "push"]])
def test_regla_de_codex_pide_confirmacion(args):
    regla = Path(__file__).resolve().parents[2] / "rules" / "push.rules"
    salida = subprocess.check_output(
        ["codex", "execpolicy", "check", "--rules", str(regla), "--", *args, "origin", "feature"],
        text=True,
    )
    assert json.loads(salida).get("decision") == "prompt"


@pytest.mark.skipif(os.name == "nt", reason="Prueba del comando POSIX de Codex")
def test_hook_desde_una_subcarpeta(tmp_path):
    repo = tmp_path / "repo con espacios"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    hooks = Path(__file__).resolve().parents[2]
    destino = repo / ".codex" / "hooks"
    destino.mkdir(parents=True)
    for script in (hooks / "hooks").glob("*.py"):
        (destino / script.name).write_bytes(script.read_bytes())
    cwd = repo / "app"
    cwd.mkdir()
    config = json.loads((hooks / "hooks.json").read_text(encoding="utf-8"))
    hook = config["hooks"]["PreToolUse"][0]["hooks"][0]
    evento = {"tool_name": "Bash", "tool_input": {"command": "git status"}, "cwd": str(cwd)}
    resultado = subprocess.run(hook["command"], shell=True, cwd=cwd, input=json.dumps(evento),
                               capture_output=True, text=True)
    assert resultado.returncode == 0, resultado.stderr
    assert json.loads(resultado.stdout) == {}
