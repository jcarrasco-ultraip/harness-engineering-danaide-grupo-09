from datetime import timedelta

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import func, select

from app.sla_breaches import Candidate, apply_breaches, detect_breaches


def _stored(engine):
    (row,) = ticket_rows(engine)
    return dict(row._mapping)


def _assign(client, headers, ticket, target):
    response = client.post(
        f"/tickets/{ticket['id']}/assign", headers=headers,
        json={"expected_assignee_id": ticket["assignee_id"], "assignee_id": target},
    )
    assert response.status_code == 200
    assert response.json() == {"assignee_id": target}


def _assert_views(client, headers, expected):
    detail = client.get(f"/tickets/{expected['id']}", headers=headers)
    listing = client.get("/tickets", headers=headers)
    assert detail.status_code == listing.status_code == 200
    assert listing.json()["total"] == 1
    (item,) = listing.json()["items"]
    for view in (detail.json(), item):
        for key in (
            "id", "client_id", "assignee_id", "level",
            "first_response_breach_marked", "resolution_breach_marked",
        ):
            assert view[key] == expected[key]


def test_r9_r10_changes_visible_only_to_authorized_readers(ticket_sessions, agents, valid_ticket_payload):
    client, engine, headers = ticket_sessions
    support = headers["soporte-demo"]
    foreign = headers["cliente-10002"]
    operations = session_for(engine, "operaciones-demo")
    created = client.post("/tickets", headers=support, json=valid_ticket_payload)
    assert created.status_code == 201
    original = _stored(engine)
    path = f"/tickets/{original['id']}"

    for target in (agents["soporte-demo"], agents["nivel-dos"], None):
        _assign(client, support, _stored(engine), target)
        expected = {**original, "assignee_id": target}
        assert _stored(engine) == expected
        for reader in (support, headers["cliente-10001"]):
            _assert_views(client, reader, expected)

        denied = client.get(path, headers=foreign)
        assert denied.status_code == 404
        assert denied.json() == {"detail": {"code": "ticket_not_found"}}
        page = client.get("/tickets", headers=foreign)
        assert page.status_code == 200
        assert page.json()["items"] == [] and page.json()["total"] == 0
        for url in (path, "/tickets"):
            forbidden = client.get(url, headers=operations)
            assert forbidden.status_code == 403
            assert forbidden.json() == {"detail": {"code": "forbidden"}}
        assert _stored(engine) == expected


@pytest.fixture
def lead(seeded_auth_engine, agents):
    return session_for(seeded_auth_engine, "nivel-tres")


@pytest.fixture
def assigned_ticket(auth_context, valid_ticket_payload, agents, lead):
    client, engine = auth_context

    def prepare(*, level, resolution_due):
        with engine.connect() as connection:
            now = connection.scalar(select(func.clock_timestamp()))
        # Alta: first response due after one hour, resolution after eight.
        created = now - timedelta(hours=12 if resolution_due else 2)
        insert_tickets(engine, [{
            **valid_ticket_payload,
            "priority": "Alta",
            "level": level,
            "created_at": created,
            "first_response_at": created + timedelta(minutes=5) if resolution_due else None,
            "first_response_text": "Recibido por soporte." if resolution_due else None,
        }])
        target = agents["nivel-dos"] if level == 1 else agents["nivel-tres"]
        before = _stored(engine)
        _assign(client, lead, before, target)
        assigned = {**before, "assignee_id": target}
        assert _stored(engine) == assigned
        with engine.connect() as connection:
            detection = detect_breaches(connection)
        assert detection.candidates == [Candidate(assigned["id"], not resolution_due, resolution_due)]
        return assigned

    return prepare


def test_r11_auto_escalation_clears_once_and_retry_keeps_new_assignment(
    assigned_ticket, ticket_sessions, agents, lead,
):
    client, engine, headers = ticket_sessions
    before = assigned_ticket(level=1, resolution_due=True)
    ticket_id = before["id"]

    assert apply_breaches(engine, ticket_id) is True
    escalated = {**before, "resolution_breach_marked": True, "level": 2, "assignee_id": None}
    assert _stored(engine) == escalated
    for reader in (headers["soporte-demo"], headers["cliente-10001"]):
        _assert_views(client, reader, escalated)

    _assign(client, lead, escalated, agents["nivel-tres"])
    reassigned = {**escalated, "assignee_id": agents["nivel-tres"]}
    assert _stored(engine) == reassigned
    assert apply_breaches(engine, ticket_id) is False
    assert _stored(engine) == reassigned
    _assert_views(client, lead, reassigned)


@pytest.mark.parametrize(("level", "mark"), [
    (1, "first_response_breach_marked"),
    (3, "resolution_breach_marked"),
])
def test_r12_mark_without_escalation_keeps_assignment(assigned_ticket, auth_context, client_headers, level, mark):
    client, engine = auth_context
    before = assigned_ticket(level=level, resolution_due=level == 3)

    assert apply_breaches(engine, before["id"]) is True

    expected = {**before, mark: True}
    assert _stored(engine) == expected
    _assert_views(client, client_headers, expected)
