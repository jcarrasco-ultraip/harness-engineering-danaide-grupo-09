from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from time import monotonic, sleep

import pytest
from auth_helpers import login_as, ticket_rows
from sqlalchemy import select, text, update

from app.main import app
from app.models import Identity, Ticket

_FIRST_RESPONSE_TEXT = "Revisamos tu caso."
_MUTATION_BODIES = {
    "escalate": {"target_level": 2},
    "first-response": {"text": _FIRST_RESPONSE_TEXT},
    "close": None,
}


@pytest.fixture
def support_context(auth_context):
    client, engine = auth_context
    token = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    return client, engine, {"Authorization": f"Bearer {token}"}


def _create_ticket(client, headers, payload):
    created = client.post("/tickets", headers=headers, json=payload)
    assert created.status_code == 201
    return created.json()["id"]


@pytest.fixture
def escalation_context(support_context, valid_ticket_payload):
    client, engine, headers = support_context
    return client, engine, headers, _create_ticket(client, headers, valid_ticket_payload)


def _set_support_level(connection, level):
    return connection.scalar(
        update(Identity).where(Identity.username == "soporte-demo").values(support_level=level).returning(Identity.id)
    )


@pytest.mark.parametrize("level", [1, 2])
def test_r1_r2_escalate_one_level_and_clear_assignment(support_context, valid_ticket_payload, level, subtests):
    client, engine, headers = support_context
    for agent_level in (level, level + 1):
        with subtests.test(agent_level=agent_level):
            ticket_id = _create_ticket(client, headers, valid_ticket_payload)
            path = f"/tickets/{ticket_id}"
            if level == 2:
                reply = client.post(f"{path}/first-response", headers=headers, json={"text": _FIRST_RESPONSE_TEXT})
                assert reply.status_code == 201
            with engine.begin() as connection:
                agent = _set_support_level(connection, agent_level)
                if level == 2:
                    connection.execute(
                        update(Ticket).where(Ticket.id == ticket_id).values(level=2, assignee_id=agent)
                    )

            before = {row.id: row._mapping for row in ticket_rows(engine)}
            response = client.post(f"{path}/escalate", headers=headers, json={"target_level": level + 1})

            assert response.status_code == 200
            assert response.json() == {"level": level + 1, "assignee_id": None}
            expected = {**before, ticket_id: {**before[ticket_id], **response.json()}}
            assert {row.id: row._mapping for row in ticket_rows(engine)} == expected


def test_r3_escalation_denies_invalid_sessions_roles_and_lower_levels(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    customer = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    operations = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=2))
    before = ticket_rows(engine)
    for credentials, status in (
        ({}, 401),
        ({"Authorization": "Bearer invalid-session"}, 401),
        ({"Authorization": f"Bearer {customer}"}, 403),
        ({"Authorization": f"Bearer {operations}"}, 403),
    ):
        for target in (ticket_id, 2**63 - 1):
            result = client.post(f"/tickets/{target}/escalate", headers=credentials, json={"target_level": 3})
            assert result.status_code == status
            assert result.json() == {"detail": {"code": "authentication_required" if status == 401 else "forbidden"}}
    denied = client.post(f"/tickets/{ticket_id}/escalate", headers=headers, json={"target_level": 3})
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
    assert ticket_rows(engine) == before


def test_r4_escalation_distinguishes_missing_and_invalid_ids(escalation_context):
    client, engine, headers, _ = escalation_context
    before = ticket_rows(engine)
    body = {"target_level": 2}
    missing = client.post(f"/tickets/{2**63 - 1}/escalate", headers=headers, json=body)
    assert missing.status_code == 404
    assert missing.json() == {"detail": {"code": "ticket_not_found"}}
    for invalid in ("0", "abc", str(2**63)):
        assert client.post(f"/tickets/{invalid}/escalate", headers=headers, json=body).status_code == 422
    assert ticket_rows(engine) == before


@pytest.mark.parametrize("closed", [True, False])
def test_r5_escalation_rejects_closed_or_maximum_level_ticket(escalation_context, closed):
    client, engine, headers, ticket_id = escalation_context
    if closed:
        assert client.post(f"/tickets/{ticket_id}/close", headers=headers).status_code == 200
    else:
        with engine.begin() as connection:
            _set_support_level(connection, 3)
            connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(level=3))
    before = ticket_rows(engine)
    response = client.post(f"/tickets/{ticket_id}/escalate", headers=headers, json={"target_level": 2})
    assert response.status_code == 409
    assert response.json() == {"detail": {"code": "ticket_closed" if closed else "invalid_level_transition"}}
    assert ticket_rows(engine) == before


def test_r6_escalation_requires_a_strict_integer_destination(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    path = f"/tickets/{ticket_id}/escalate"
    before = ticket_rows(engine)
    invalid = [{"target_level": value} for value in (None, True, 1, 4, "2", 2.0, "private-value")]
    for body in [*invalid, {}, {"target_level": 2, "private-field": "private-value"}]:
        response = client.post(path, headers=headers, json=body)
        assert response.status_code == 422
        assert "private-" not in response.text
    assert client.post(path, headers=headers, content=b"{").status_code == 422
    assert ticket_rows(engine) == before


def test_r6_escalation_rejects_skips_and_retries(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    with engine.begin() as connection:
        _set_support_level(connection, 2)
    path = f"/tickets/{ticket_id}/escalate"

    def assert_conflict(target):
        before = ticket_rows(engine)
        rejected = client.post(path, headers=headers, json={"target_level": target})
        assert rejected.status_code == 409
        assert rejected.json() == {"detail": {"code": "invalid_level_transition"}}
        assert ticket_rows(engine) == before

    assert_conflict(3)
    assert client.post(path, headers=headers, json={"target_level": 2}).status_code == 200
    assert_conflict(2)


def test_r8_escalated_ticket_in_detail_and_filtered_page(escalation_context, valid_ticket_payload):
    client, engine, support, ticket_id = escalation_context
    owner = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    other = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    with engine.begin() as connection:
        agent = _set_support_level(connection, 1)
        connection.execute(update(Ticket).where(Ticket.id == ticket_id).values(assignee_id=agent))
    for priority in ("Alta", "Baja"):
        _create_ticket(client, support, {**valid_ticket_payload, "priority": priority})
    path = f"/tickets/{ticket_id}"
    assert client.post(f"{path}/escalate", headers=support, json={"target_level": 2}).status_code == 200

    for headers in (support, {"Authorization": f"Bearer {owner}"}):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        page = client.get("/tickets", params={"priority": "Alta", "page": 2, "page_size": 1}, headers=headers)
        assert page.status_code == 200
        assert page.json()["total"] == 2
        (item,) = page.json()["items"]
        for ticket in (detail.json(), item):
            assert ticket["id"] == ticket_id
            assert ticket["level"] == 2
            assert ticket["assignee_id"] is None
    foreign = {"Authorization": f"Bearer {other}"}
    assert client.get(path, headers=foreign).status_code == 404
    assert client.get("/tickets", headers=foreign).json()["items"] == []


def test_escalation_openapi_contract():
    operation = app.openapi()["paths"]["/tickets/{id}/escalate"]["post"]
    assert set(operation["responses"]) == {"200", "401", "403", "404", "409", "422", "500"}
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert schema["required"] == ["target_level"]
    assert schema["additionalProperties"] is False
    field = schema["properties"]["target_level"]
    assert (field["type"], field["minimum"], field["maximum"]) == ("integer", 2, 3)


def test_r9_lower_level_agent_can_read_but_cannot_modify_after_escalation(escalation_context):
    client, engine, headers, ticket_id = escalation_context
    path = f"/tickets/{ticket_id}"
    assert client.post(f"{path}/escalate", headers=headers, json={"target_level": 2}).status_code == 200
    before = ticket_rows(engine)

    detail = client.get(path, headers=headers)
    assert detail.status_code == 200
    assert detail.json()["level"] == 2

    for action, body in {**_MUTATION_BODIES, "escalate": {"target_level": 3}}.items():
        denied = client.post(f"{path}/{action}", headers=headers, json=body)
        assert denied.status_code == 403
        assert denied.json() == {"detail": {"code": "forbidden"}}
    assert ticket_rows(engine) == before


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


def _queue_ticket_mutations(escalation_context, first, second):
    client, engine, headers, ticket_id = escalation_context
    with pytest.MonkeyPatch.context() as env, ThreadPoolExecutor(max_workers=2) as executor:
        # Bound PostgreSQL waits even if a worker cannot be cancelled.
        env.setenv("PGOPTIONS", "-c statement_timeout=30s")
        with engine.begin() as holder, engine.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            holder.execute(select(Ticket.id).where(Ticket.id == ticket_id).with_for_update())
            blocker = holder.scalar(text("SELECT pg_backend_pid()"))
            requests = []
            # Confirm that each request waits behind the previous locker before releasing the row.
            for action in (first, second):
                request = executor.submit(
                    client.post, f"/tickets/{ticket_id}/{action}", headers=headers, json=_MUTATION_BODIES[action]
                )
                requests.append(request)
                blocker = _wait_for_blocked_request(observer, blocker, request)

        return tuple(request.result(timeout=10) for request in requests)


def test_r7_concurrent_requests_to_same_level_escalate_once(escalation_context):
    _, engine, _, _ = escalation_context
    with engine.begin() as connection:
        _set_support_level(connection, 2)
    before = ticket_rows(engine)[0]._mapping

    success, conflict = _queue_ticket_mutations(escalation_context, "escalate", "escalate")

    assert success.status_code == 200
    assert success.json() == {"level": 2, "assignee_id": None}
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": {"code": "invalid_level_transition"}}
    assert ticket_rows(engine)[0]._mapping == {**before, **success.json()}


@pytest.mark.parametrize("second", ["close", "first-response", "escalate"])
def test_r9_escalation_denies_waiting_lower_level_mutation(escalation_context, second):
    _, engine, _, _ = escalation_context
    before = ticket_rows(engine)[0]._mapping

    escalated, denied = _queue_ticket_mutations(escalation_context, "escalate", second)

    assert escalated.status_code == 200
    assert escalated.json() == {"level": 2, "assignee_id": None}
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
    assert ticket_rows(engine)[0]._mapping == {**before, **escalated.json()}


def test_r9_escalation_rejects_ticket_closed_while_waiting(escalation_context):
    _, engine, _, _ = escalation_context
    before = ticket_rows(engine)[0]._mapping

    closed, denied = _queue_ticket_mutations(escalation_context, "close", "escalate")

    assert closed.status_code == 200
    assert closed.json()["status"] == "cerrado"
    assert denied.status_code == 409
    assert denied.json() == {"detail": {"code": "ticket_closed"}}
    assert ticket_rows(engine)[0]._mapping == {
        **before,
        "status": "cerrado",
        "closed_at": datetime.fromisoformat(closed.json()["closed_at"]),
    }


def test_r9_escalation_preserves_first_response_registered_while_waiting(escalation_context):
    _, engine, _, _ = escalation_context
    before = ticket_rows(engine)[0]._mapping

    reply, escalated = _queue_ticket_mutations(escalation_context, "first-response", "escalate")

    assert reply.status_code == 201
    assert reply.json()["text"] == _FIRST_RESPONSE_TEXT
    assert escalated.status_code == 200
    assert escalated.json() == {"level": 2, "assignee_id": None}
    assert ticket_rows(engine)[0]._mapping == {
        **before,
        **escalated.json(),
        "first_response_text": _FIRST_RESPONSE_TEXT,
        "first_response_at": datetime.fromisoformat(reply.json()["registered_at"]),
    }
