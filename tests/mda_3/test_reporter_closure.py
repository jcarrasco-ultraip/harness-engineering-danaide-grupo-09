from datetime import datetime

import pytest
from auth_helpers import session_for, ticket_rows
from sqlalchemy import update
from ticket_concurrency import queue_ticket_mutations

from app.models import Ticket


@pytest.fixture
def open_ticket(auth_context, client_headers, valid_ticket_payload):
    client, engine = auth_context
    created = client.post("/tickets", headers=client_headers, json=valid_ticket_payload)
    assert created.status_code == 201
    (stored,) = ticket_rows(engine)
    assert stored.reporter_name == valid_ticket_payload["reporter_name"]
    assert stored.reporter_contact == valid_ticket_payload["reporter_contact"]
    return f"/tickets/{stored.id}"


def _closed_row(before, response):
    return {
        **before._mapping, "status": "cerrado", "closed_at": datetime.fromisoformat(response.json()["closed_at"]),
        "reporter_name": None, "reporter_contact": None,
    }


def test_r7_r8_r12_only_target_loses_reporter(open_ticket, auth_context, support_headers, valid_ticket_payload, agents):
    client, engine = auth_context
    other = client.post("/tickets", headers=support_headers, json=valid_ticket_payload)
    assert other.status_code == 201
    assigned = client.post(f"{open_ticket}/assign", headers=support_headers, json={
        "expected_assignee_id": None, "assignee_id": agents["nivel-dos"],
    })
    assert assigned.status_code == 200
    reply = client.post(f"{open_ticket}/first-response", headers=support_headers, json={"text": "Resuelto."})
    assert reply.status_code == 201
    before, sibling = ticket_rows(engine)
    assert before.client_id == sibling.client_id
    assert before.reporter_contact == sibling.reporter_contact == valid_ticket_payload["reporter_contact"]
    assert before.reporter_name == sibling.reporter_name == valid_ticket_payload["reporter_name"]

    result = client.post(f"{open_ticket}/close", headers=support_headers)

    assert result.status_code == 200
    closed, untouched = ticket_rows(engine)
    assert closed._mapping == _closed_row(before, result)
    assert untouched == sibling


def test_r10_insufficient_level_and_retry_preserve_each_state(open_ticket, auth_context, support_headers, agents):
    client, engine = auth_context
    with engine.begin() as connection:
        connection.execute(update(Ticket).values(level=2))
    path = f"{open_ticket}/close"
    initial = ticket_rows(engine)
    denied = client.post(path, headers=support_headers)
    assert denied.status_code == 403
    assert ticket_rows(engine) == initial

    senior = session_for(engine, "nivel-dos")
    accepted = client.post(path, headers=senior)
    assert accepted.status_code == 200
    closed = ticket_rows(engine)
    assert closed[0]._mapping == _closed_row(initial[0], accepted)
    retry = client.post(path, headers=senior)
    assert retry.status_code == 409
    assert retry.json() == {"detail": {"code": "ticket_closed"}}
    assert ticket_rows(engine) == closed


def test_r10_failed_commit_restores_reporter(open_ticket, auth_context, support_headers, caplog):
    client, engine = auth_context
    before = ticket_rows(engine)
    # Raise at commit, after UPDATE ... RETURNING has produced the closure.
    with engine.begin() as conn:
        conn.exec_driver_sql("""
            CREATE FUNCTION reject_test_closure() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Rejected: %% / %%', OLD.reporter_name, OLD.reporter_contact;
            END;
            $$
        """)
        conn.exec_driver_sql("""
            CREATE CONSTRAINT TRIGGER reject_test_closure
            AFTER UPDATE ON tickets DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW WHEN (NEW.status = 'cerrado')
            EXECUTE FUNCTION reject_test_closure()
        """)
    try:
        failed = client.post(f"{open_ticket}/close", headers=support_headers)
        assert failed.status_code == 500
        assert failed.json() == {"detail": {"code": "internal_error"}}
        for value in (before[0].reporter_name, before[0].reporter_contact):
            assert value not in failed.text + caplog.text
        assert ticket_rows(engine) == before
    finally:
        with engine.begin() as conn:
            conn.exec_driver_sql("DROP TRIGGER reject_test_closure ON tickets")
            conn.exec_driver_sql("DROP FUNCTION reject_test_closure()")


def test_r11_concurrent_agents_confirm_one_anonymous_closure(open_ticket, auth_context, support_headers, agents):
    client, engine = auth_context
    (before,) = ticket_rows(engine)
    first = ("close", support_headers, None)
    second = ("close", session_for(engine, "nivel-dos"), None)
    accepted, rejected = queue_ticket_mutations(client, engine, before.id, first, second)

    assert accepted.status_code == 200
    assert rejected.status_code == 409
    assert rejected.json() == {"detail": {"code": "ticket_closed"}}
    (closed,) = ticket_rows(engine)
    assert closed._mapping == _closed_row(before, accepted)
