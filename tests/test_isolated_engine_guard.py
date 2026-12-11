import pytest

from conftest import _require_test_database


@pytest.mark.parametrize("database_name", [None, "mesa_ayuda", "mesa_ayuda_prod"])
def test_isolated_engine_rejects_non_test_database(database_name: str | None) -> None:
    with pytest.raises(RuntimeError, match="ends in '_test'"):
        _require_test_database(database_name)


def test_isolated_engine_accepts_test_database() -> None:
    _require_test_database("mesa_ayuda_test")
