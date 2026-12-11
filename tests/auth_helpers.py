"""Synthetic credentials and helpers shared by HTTP integration tests."""

from collections.abc import Sequence

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine, Row

from app.models import Ticket


SYNTHETIC_PASSWORDS = {
    "MDA_SEED_PASSWORD_CLIENT_10001": "synthetic-client-10001-password",
    "MDA_SEED_PASSWORD_CLIENT_10002": "synthetic-client-10002-password",
    "MDA_SEED_PASSWORD_SUPPORT": "synthetic-support-password",
    "MDA_SEED_PASSWORD_OPERATIONS": "synthetic-operations-password",
}


def login_as(client: TestClient | httpx2.Client, username: str, password_name: str) -> str:
    response = client.post(
        "/auth/login", json={"username": username, "password": SYNTHETIC_PASSWORDS[password_name]}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def ticket_rows(engine: Engine) -> Sequence[Row]:
    with engine.connect() as connection:
        return connection.execute(select(Ticket.__table__).order_by(Ticket.id)).all()
