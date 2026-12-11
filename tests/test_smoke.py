from fastapi.testclient import TestClient
import pytest

from app.database import get_database_url
from app.main import app


def test_api_starts_and_serves_liveness() -> None:
    with TestClient(app) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("drivername", ["postgresql", "postgresql+psycopg"])
def test_readiness_checks_postgres_connection(
    drivername: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    database_url = get_database_url().set(drivername=drivername)
    monkeypatch.setenv("DATABASE_URL", database_url.render_as_string(hide_password=False))

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_returns_503_with_invalid_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "invalid database URL")

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "database_unavailable"}}
