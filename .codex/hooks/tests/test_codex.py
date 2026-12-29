import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("tool,command,blocked", [
    ("Bash", "git push origin HEAD:main", True),
    ("Bash", "cat secrets/token", True),
    ("Bash", "git status", False),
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
