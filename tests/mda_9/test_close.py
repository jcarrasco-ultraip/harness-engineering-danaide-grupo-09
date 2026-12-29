from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from time import monotonic, sleep

import pytest
from alembic import command
from alembic.config import Config
from auth_helpers import SYNTHETIC_PASSWORDS, login_as, ticket_rows
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.pool import NullPool

from app.main import app
from app.models import Identity, Ticket
from app.seed import seed_initial_data


@pytest.fixture
def close_context(auth_context, valid_ticket_payload):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/tickets", headers=headers, json=valid_ticket_payload)
    assert created.status_code == 201
    return client, engine, headers, created.json()["id"]


@pytest.mark.parametrize("answered", [False, True])
def test_r1_r2_r3_close_records_server_time_and_preserves_ticket(close_context, answered):
    client, engine, headers, ticket_id = close_context
    if answered:
        response = client.post(
            f"/tickets/{ticket_id}/first-response", headers=headers, json={"text": "Acceso restablecido."}
        )
        assert response.status_code == 201
        with engine.begin() as connection:
            agent = connection.scalar(
                update(Identity).where(Identity.username == "soporte-demo").values(support_level=3).returning(Identity.id)
            )
            connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(assignee_id=agent, level=2))

    before = ticket_rows(engine)[0]._mapping
    with engine.connect() as observer:
        earliest = observer.scalar(text("SELECT clock_timestamp()"))
        response = client.post(f"/tickets/{ticket_id}/close", headers=headers)
        latest = observer.scalar(text("SELECT clock_timestamp()"))

    assert response.status_code == 200
    assert before["closed_at"] is None
    assert response.json()["status"] == "cerrado"
    closed_at = datetime.fromisoformat(response.json()["closed_at"])
    assert closed_at.tzinfo == UTC
    assert earliest <= closed_at <= latest
    assert ticket_rows(engine)[0]._mapping == {**before, "status": "cerrado", "closed_at": closed_at}


def test_r4_close_denies_invalid_session_wrong_role_and_lower_level(close_context, valid_ticket_payload, subtests):
    client, engine, headers, open_id = close_context
    created = client.post("/tickets", headers=headers, json=valid_ticket_payload)
    assert created.status_code == 201
    closed_id = created.json()["id"]
    assert client.post(f"/tickets/{closed_id}/close", headers=headers).status_code == 200
    customer = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    operations = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id.in_([open_id, closed_id])).values(level=2))
    before = ticket_rows(engine)
    for state, target in (("open", open_id), ("closed", closed_id), ("missing", 2**63 - 1)):
        with subtests.test(state=state):
            path = f"/tickets/{target}/close"
            for credentials, status in (
                ({}, 401),
                ({"Authorization": "Bearer invalid-session"}, 401),
                ({"Authorization": f"Bearer {customer}"}, 403),
                ({"Authorization": f"Bearer {operations}"}, 403),
            ):
                response = client.post(path, headers=credentials)
                assert response.status_code == status
                code = "authentication_required" if status == 401 else "forbidden"
                assert response.json()["detail"]["code"] == code
            if state != "missing":
                response = client.post(path, headers=headers)
                assert response.status_code == 403
                assert response.json() == {"detail": {"code": "forbidden"}}
            assert ticket_rows(engine) == before


def test_r5_close_distinguishes_missing_and_invalid_ids(close_context):
    client, engine, headers, _ = close_context
    before = ticket_rows(engine)
    response = client.post(f"/tickets/{2**63 - 1}/close", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"detail": {"code": "ticket_not_found"}}
    for invalid in ("0", "abc", str(2**63)):
        assert client.post(f"/tickets/{invalid}/close", headers=headers).status_code == 422
    assert ticket_rows(engine) == before


def test_r6_repeated_close_preserves_original_date(close_context):
    client, engine, headers, ticket_id = close_context
    path = f"/tickets/{ticket_id}/close"
    assert client.post(path, headers=headers).status_code == 200
    before = ticket_rows(engine)
    repeated = client.post(path, headers=headers)
    assert repeated.status_code == 409
    assert repeated.json() == {"detail": {"code": "ticket_closed"}}
    assert ticket_rows(engine) == before


def test_r1_r3_migration_preserves_open_tickets_and_allows_closing(fresh_database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", fresh_database_url.render_as_string(hide_password=False))
    config = Config("alembic.ini")
    command.upgrade(config, "0003_ticket_first_response")
    engine = create_engine(fresh_database_url, poolclass=NullPool)
    seed_initial_data(engine, SYNTHETIC_PASSWORDS)
    with engine.begin() as connection:
        before = connection.execute(text("""
            INSERT INTO tickets (client_id, category_id, priority, description, first_response_text, first_response_at)
            SELECT 10001, (SELECT min(id) FROM categories), 'Media', 'Caso sintético', message,
                   CASE WHEN message IS NOT NULL THEN clock_timestamp() END
            FROM (VALUES (NULL), ('En revisión')) AS responses(message)
            RETURNING *
        """)).mappings().all()
    command.upgrade(config, "0004_ticket_closed_at")
    with engine.connect() as connection:
        migrated = connection.execute(text("SELECT * FROM tickets ORDER BY id")).mappings().all()
    assert migrated == [{**original, "closed_at": None} for original in before]

    command.upgrade(config, "head")
    with TestClient(app) as client:
        token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
        for original in before:
            ticket_id = original["id"]
            statement = select(Ticket.__table__).where(Ticket.id == ticket_id)
            with engine.connect() as connection:
                before_close = connection.execute(statement).mappings().one()
            assert {column: before_close[column] for column in original} == dict(original)
            assert before_close["closed_at"] is None
            response = client.post(f"/tickets/{ticket_id}/close", headers={"Authorization": f"Bearer {token}"})
            assert response.status_code == 200
            closed_at = datetime.fromisoformat(response.json()["closed_at"])
            with engine.connect() as connection:
                closed = connection.execute(statement).mappings().one()
            assert closed == {**before_close, "status": "cerrado", "closed_at": closed_at}


def _wait_for_blocked_request(observer, blocker_pid, request):
    blocked_pid = text(
        "SELECT pid FROM pg_stat_activity "
        "WHERE datname = current_database() AND :blocker = ANY(pg_blocking_pids(pid))"
    )
    deadline = monotonic() + 10
    while monotonic() < deadline:
        pid = observer.scalar(blocked_pid, {"blocker": blocker_pid})
        if pid is not None:
            return pid
        if request.done():
            pytest.fail(f"Request finished without waiting for the ticket lock: {request.result().status_code}")
        sleep(0.01)
    pytest.fail(f"No request was observed waiting for PostgreSQL backend {blocker_pid}")


def _race_on_ticket(close_context, first, second):
    client, engine, headers, ticket_id = close_context

    # Queue both requests on the same row, in the requested order, before releasing it.
    with pytest.MonkeyPatch.context() as env, ThreadPoolExecutor(max_workers=2) as executor:
        # A future timeout alone cannot interrupt a worker waiting inside PostgreSQL.
        env.setenv("PGOPTIONS", "-c statement_timeout=30s")
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            blocker = holder.scalar(text("SELECT pg_backend_pid()"))
            requests = []
            for action in (first, second):
                body = {"json": {"text": "Acceso restablecido."}} if action == "first-response" else {}
                request = executor.submit(client.post, f"/tickets/{ticket_id}/{action}", headers=headers, **body)
                requests.append(request)
                blocker = _wait_for_blocked_request(observer, blocker, request)
            before_release = holder.scalar(text("SELECT clock_timestamp()"))

        responses = [request.result(timeout=10) for request in requests]

    with engine.connect() as connection:
        ticket = connection.execute(select(Ticket.__table__).where(Ticket.id == ticket_id)).one()
    return responses, before_release, ticket


def test_r2_r7_concurrent_closes_record_one_date_after_waiting(close_context):
    (success, conflict), before_release, ticket = _race_on_ticket(close_context, "close", "close")

    assert success.status_code == 200
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": {"code": "ticket_closed"}}
    assert ticket.status == "cerrado"
    assert before_release <= ticket.closed_at == datetime.fromisoformat(success.json()["closed_at"])


@pytest.mark.parametrize("first", ["close", "first-response"])
def test_r9_concurrent_close_preserves_only_an_earlier_first_response(close_context, first):
    second = "first-response" if first == "close" else "close"
    responses, _, ticket = _race_on_ticket(close_context, first, second)
    close, reply = responses if first == "close" else reversed(responses)

    assert close.status_code == 200
    assert ticket.status == "cerrado"
    assert ticket.closed_at == datetime.fromisoformat(close.json()["closed_at"])
    if first == "close":
        assert reply.status_code == 409
        assert reply.json() == {"detail": {"code": "ticket_closed"}}
        assert ticket.first_response_text is None
        assert ticket.first_response_at is None
    else:
        assert reply.status_code == 201
        assert ticket.first_response_text == reply.json()["text"] == "Acceso restablecido."
        assert ticket.first_response_at == datetime.fromisoformat(reply.json()["registered_at"])
        assert ticket.first_response_at <= ticket.closed_at
