"""Synthetic credentials and helpers shared by HTTP integration tests."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
import secrets

import httpx2
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.engine import Engine, Row

from app.auth import _hash_session_token
from app.models import Category, Identity, Session, Ticket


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


def session_headers(engine: Engine, usernames: Sequence[str]) -> dict[str, dict[str, str]]:
    """Create real, isolated bearer sessions without testing password verification again."""
    tokens = {username: secrets.token_urlsafe(32) for username in usernames}
    expires_at = datetime.now(UTC) + timedelta(hours=1)
    with engine.begin() as connection:
        ids = dict(connection.execute(select(Identity.username, Identity.id)).all())
        connection.execute(Session.__table__.insert(), [
            {"identity_id": ids[name], "token_hash": _hash_session_token(token), "expires_at": expires_at}
            for name, token in tokens.items()
        ])
    return {name: {"Authorization": f"Bearer {token}"} for name, token in tokens.items()}


def session_for(engine: Engine, username: str) -> dict[str, str]:
    return session_headers(engine, (username,))[username]


def insert_tickets(engine: Engine, tickets: list[dict]) -> list[dict]:
    """Insert a batch and return the expected list items in input order."""
    with engine.begin() as connection:
        categories = dict(connection.execute(select(Category.name, Category.id)).all())
        rows = []
        for ticket in tickets:
            row = dict(ticket, receipt_acknowledged=True)
            row["category_id"] = categories[row.pop("category")]
            rows.append(row)
        statement = Ticket.__table__.insert().returning(Ticket.id, sort_by_parameter_order=True)
        ids = connection.execute(statement, rows).scalars().all()
    return [
        {
            "id": ticket_id,
            "client_id": ticket["client_id"],
            "category": ticket["category"],
            "priority": ticket["priority"],
            "description": ticket["description"],
            "created_at": ticket["created_at"].isoformat().replace("+00:00", "Z"),
            "status": ticket.get("status", "abierto"),
            "level": ticket.get("level", 1),
            "assignee_id": ticket.get("assignee_id"),
            "first_response_breach_marked": ticket.get("first_response_breach_marked", False),
            "resolution_breach_marked": ticket.get("resolution_breach_marked", False),
        }
        for ticket, ticket_id in zip(tickets, ids, strict=True)
    ]
