import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy.engine import URL

from conftest import _require_test_database


@pytest.mark.parametrize("database_name", [None, "mesa_ayuda", "mesa_ayuda_prod"])
def test_isolated_engine_rejects_non_test_database(database_name: str | None) -> None:
    with pytest.raises(RuntimeError, match="ends in '_test'"):
        _require_test_database(database_name)


def test_isolated_engine_accepts_test_database() -> None:
    _require_test_database("mesa_ayuda_test")


def test_migrated_engine_rejects_non_test_database_before_connecting(
    tmp_path: Path, pytestconfig: pytest.Config
) -> None:
    database_url = URL.create("postgresql", database="mesa_ayuda", query={"host": str(tmp_path)})
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            "tests/test_initial_migration.py::test_initial_migration_creates_expected_tables",
        ],
        cwd=pytestconfig.rootpath,
        env={**os.environ, "DATABASE_URL": database_url.render_as_string()},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "ends in '_test'" in output, output
