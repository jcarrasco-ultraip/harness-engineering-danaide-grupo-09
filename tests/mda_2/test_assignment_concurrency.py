from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from ticket_concurrency import queue_ticket_mutations


def _assign(headers, expected, target):
    return "assign", headers, {"expected_assignee_id": expected, "assignee_id": target}


@pytest.fixture
def race(auth_context, valid_ticket_payload):
    client, engine = auth_context

    def run(first, second, *, initial=None):
        insert_tickets(engine, [{
            **valid_ticket_payload,
            "created_at": datetime.now(UTC) - timedelta(hours=2),
            "assignee_id": initial,
            "first_response_breach_marked": True,
        }])
        (before,) = ticket_rows(engine)
        responses = queue_ticket_mutations(client, engine, before.id, first, second)
        (after,) = ticket_rows(engine)
        return responses, before._mapping, after._mapping

    return run


@pytest.fixture
def senior(seeded_auth_engine, agents):
    return session_for(seeded_auth_engine, "nivel-dos")


@pytest.mark.parametrize("taken", [False, True], ids=["two-claims", "replace-vs-clear"])
def test_r8_r9_only_first_change_commits(race, agents, support_headers, senior, taken):
    own, other = agents["soporte-demo"], agents["nivel-dos"]
    initial = agents["nivel-tres"] if taken else None
    first = _assign(support_headers, initial, own)
    second = _assign(senior, initial, None if taken else other)

    (accepted, rejected), before, after = race(first, second, initial=initial)

    assert accepted.status_code == 200
    assert accepted.json() == {"assignee_id": own}
    assert rejected.status_code == 409
    assert rejected.json() == {"detail": {"code": "assignment_conflict"}}
    assert after == {**before, "assignee_id": own}


@pytest.mark.parametrize("close_first", [False, True], ids=["assign-first", "close-first"])
def test_r7_r9_close_keeps_the_last_confirmed_assignment(race, agents, support_headers, senior, close_first):
    initial, target = agents["soporte-demo"], agents["nivel-dos"]
    assign = _assign(senior, initial, target)
    close = ("close", support_headers, None)

    if close_first:
        (closed, changed), before, after = race(close, assign, initial=initial)
        assert changed.status_code == 409
        assert changed.json() == {"detail": {"code": "ticket_closed"}}
    else:
        (changed, closed), before, after = race(assign, close, initial=initial)
        assert changed.status_code == 200
        assert changed.json() == {"assignee_id": target}

    assert closed.status_code == 200
    assert closed.json()["status"] == "cerrado"
    assert after == {
        **before, "status": "cerrado", "closed_at": datetime.fromisoformat(closed.json()["closed_at"]),
        "assignee_id": initial if close_first else target,
        "reporter_name": None, "reporter_contact": None,
    }


def test_r11_manual_escalation_clears_even_a_qualified_assignee(race, agents, support_headers, senior):
    target = agents["nivel-dos"]
    assign = _assign(senior, None, target)
    escalate = ("escalate", support_headers, {"target_level": 2})

    (changed, escalated), before, after = race(assign, escalate)

    assert changed.status_code == 200
    assert changed.json() == {"assignee_id": target}
    assert escalated.status_code == 200
    assert escalated.json() == {"level": 2, "assignee_id": None}
    assert after == {**before, "level": 2, "assignee_id": None}


def test_r4_escalation_disqualifies_waiting_caller(race, agents, support_headers, senior):
    escalate = ("escalate", senior, {"target_level": 2})
    assign = _assign(support_headers, None, agents["nivel-dos"])

    (escalated, denied), before, after = race(escalate, assign)

    assert escalated.status_code == 200
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
    assert after == {**before, "level": 2}


def test_r6_escalation_disqualifies_waiting_recipient(race, agents, support_headers, senior):
    escalate = ("escalate", support_headers, {"target_level": 2})
    assign = _assign(senior, None, agents["soporte-demo"])

    (escalated, denied), before, after = race(escalate, assign)

    assert escalated.status_code == 200
    assert denied.status_code == 422
    assert denied.json() == {"detail": [{
        "type": "value_error", "loc": ["body", "assignee_id"], "msg": "Invalid assignee",
    }]}
    assert after == {**before, "level": 2}
