from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from auth_helpers import insert_tickets, session_for, ticket_rows
from sqlalchemy import select, update

from app.models import Identity, Session, Ticket

REPORT_PATH = "/reports/sla-compliance"
DAY = "2026-03-31"
PERIOD = {"created_from": DAY, "created_to": DAY}
CUTOFF = datetime(2026, 4, 1, tzinfo=UTC)


@pytest.fixture
def operations_headers(seeded_auth_engine):
    return session_for(seeded_auth_engine, "operaciones-demo")


def test_r1_report_checks_session_before_period(auth_context, operations_headers, subtests):
    client, engine = auth_context
    with engine.begin() as connection:
        connection.execute(update(Session).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))

    for case, headers, params in (
        ("missing", {}, PERIOD),
        ("malformed", {"Authorization": "Bearer synthetic malformed token"}, PERIOD),
        ("expired", operations_headers, {"created_from": "invalid"}),
    ):
        with subtests.test(case=case):
            response = client.get(REPORT_PATH, headers=headers, params=params)
            assert response.status_code == 401
            assert response.headers["WWW-Authenticate"] == "Bearer"
            assert response.json() == {"detail": {"code": "authentication_required"}}


def test_r2_report_denies_client_and_support(
    auth_context, client_headers, support_headers, operations_headers, subtests,
):
    client, _ = auth_context
    for role, headers in (("client", client_headers), ("support", support_headers)):
        for period_is_valid, params in ((True, PERIOD), (False, {"created_from": "invalid"})):
            with subtests.test(role=role, period_is_valid=period_is_valid):
                response = client.get(REPORT_PATH, headers=headers, params=params)
                assert response.status_code == 403
                assert response.json() == {"detail": {"code": "forbidden"}}

    response = client.get("/tickets", headers=operations_headers)
    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "forbidden"}}


def test_r3_report_rejects_invalid_period_without_echoing_input(auth_context, operations_headers, subtests):
    client, _ = auth_context
    cases = {
        "missing": [("created_from", DAY)],
        "empty": [("created_from", ""), ("created_to", DAY)],
        "duplicate": [*PERIOD.items(), ("created_to", DAY)],
        "wrong format": [("created_from", "20260331"), ("created_to", DAY)],
        "impossible date": [("created_from", "2026-02-30"), ("created_to", DAY)],
        "inverted": [("created_from", "2026-04-01"), ("created_to", DAY)],
        "future": [("created_from", DAY), ("created_to", "9999-12-31")],
        "extra": [*PERIOD.items(), ("synthetic-parameter", "synthetic-value")],
    }
    for case, params in cases.items():
        with subtests.test(case=case):
            response = client.get(REPORT_PATH, headers=operations_headers, params=params)
            assert response.status_code == 422
            payload = response.json()
            assert set(payload) == {"detail"}
            assert payload == {"detail": [{"type": "value_error", "loc": ["query"], "msg": "Invalid report period"}]}
            assert all(name not in response.text for name, _ in params)
            assert all(value not in response.text for _, value in params if value)


def test_r3_r4_utc_midnight_finishes_the_previous_day(auth_context, operations_headers, monkeypatch):
    client, _ = auth_context
    clock = Mock(wraps=datetime)
    monkeypatch.setattr("app.sla_compliance_report.datetime", clock)

    clock.now.return_value = CUTOFF - timedelta(microseconds=1)
    before = client.get(REPORT_PATH, headers=operations_headers, params=PERIOD)
    assert before.status_code == 422

    clock.now.return_value = CUTOFF
    after = client.get(REPORT_PATH, headers=operations_headers, params=PERIOD)
    assert after.status_code == 200


def test_r4_report_returns_both_empty_groups_for_one_finished_day(auth_context, operations_headers):
    client, _ = auth_context
    response = client.get(REPORT_PATH, headers=operations_headers, params=PERIOD)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    empty = {"met": 0, "breached": 0, "pending": 0, "denominator": 0, "compliance_percentage": None}
    assert response.json() == {"first_response": empty, "resolution": empty}


def test_r4_openapi_declares_period_security_and_responses(auth_context):
    client, _ = auth_context
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    paths = schema["paths"]
    assert REPORT_PATH in paths
    operation = paths[REPORT_PATH]["get"]
    assert {(param["name"], param["in"], param["required"]) for param in operation["parameters"]} == {
        ("created_from", "query", True),
        ("created_to", "query", True),
    }
    assert operation["security"] == [{"TicketBearer": []}]
    assert {"200", "401", "403", "422"} <= operation["responses"].keys()
    assert operation["responses"]["200"]["headers"]["Cache-Control"]["schema"]["const"] == "no-store"
    response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    models = schema["components"]["schemas"]
    report = models[response_schema["$ref"].rsplit("/", maxsplit=1)[1]]
    assert report["additionalProperties"] is False
    assert set(report["required"]) == {"first_response", "resolution"}
    for group in report["properties"].values():
        fields = models[group["$ref"].rsplit("/", maxsplit=1)[1]]
        assert fields["additionalProperties"] is False
        assert set(fields["required"]) == {"met", "breached", "pending", "denominator", "compliance_percentage"}


def _ticket(client_id, minutes_before_cutoff, *, answered_at=None, closed_at=None):
    return {
        "client_id": client_id,
        "category": "Accesos",
        "priority": "Urgente",
        "description": f"Descripción sintética de {client_id}",
        "created_at": CUTOFF - timedelta(minutes=minutes_before_cutoff),
        "first_response_at": answered_at,
        "first_response_text": f"Respuesta sintética de {client_id}" if answered_at else None,
        "closed_at": closed_at,
        "status": "cerrado" if closed_at else "abierto",
    }


def test_r5_r6_r7_r8_r9_r11_report_exposes_only_aggregates_and_preserves_history(auth_context, operations_headers):
    client, engine = auth_context
    early_response = CUTOFF - timedelta(minutes=295)
    _, _, _, pending, expired, _ = insert_tickets(engine, [
        _ticket(10001, 300, answered_at=early_response, closed_at=CUTOFF - timedelta(hours=4)),
        _ticket(10002, 300, answered_at=early_response, closed_at=CUTOFF - timedelta(minutes=30)),
        _ticket(10001, 300),
        _ticket(10002, 10),
        _ticket(10001, 60),
        _ticket(10001, 1441),
    ])
    expected = {
        "first_response": {"met": 2, "breached": 2, "pending": 1, "denominator": 4, "compliance_percentage": 50},
        "resolution": {"met": 1, "breached": 2, "pending": 2, "denominator": 3, "compliance_percentage": 33.33},
    }
    before = client.get(REPORT_PATH, headers=operations_headers, params=PERIOD)
    assert before.status_code == 200
    assert before.json() == expected
    for group in before.json().values():
        assert all(type(group[key]) is int for key in ("met", "breached", "pending", "denominator"))
        assert type(group["compliance_percentage"]) in (int, float)

    with engine.begin() as connection:
        connection.execute(update(Ticket).where(Ticket.id == pending["id"]).values(
            first_response_at=CUTOFF + timedelta(minutes=1),
            first_response_text="Respuesta sintética posterior al corte",
            closed_at=CUTOFF + timedelta(minutes=2),
            status="cerrado",
            reporter_name=None, reporter_contact=None,
        ))
        connection.execute(update(Ticket).where(Ticket.id == expired["id"]).values(
            closed_at=CUTOFF + timedelta(hours=5),
            first_response_breach_marked=True,
            resolution_breach_marked=True,
            status="cerrado",
            reporter_name=None, reporter_contact=None,
        ))

    after = client.get(REPORT_PATH, headers=operations_headers, params=PERIOD)
    assert after.status_code == 200
    assert after.json() == expected


def test_r12_report_preserves_ticket_rows(
    auth_context, client_headers, operations_headers, list_sql_queries, subtests,
):
    client, engine = auth_context
    with engine.connect() as connection:
        assignee_id = connection.execute(
            select(Identity.id).where(Identity.username == "soporte-demo")
        ).scalar_one()
    insert_tickets(engine, [{**_ticket(10001, 300), "level": 2, "assignee_id": assignee_id}])
    before = ticket_rows(engine)
    cases = (
        (200, operations_headers, PERIOD),
        (401, {}, PERIOD),
        (403, client_headers, PERIOD),
        (422, operations_headers, {}),
    )
    for status, headers, params in cases:
        with subtests.test(status=status):
            list_sql_queries.clear()
            response = client.get(REPORT_PATH, headers=headers, params=params)
            assert response.status_code == status
            if status != 200:
                assert not list_sql_queries
            assert ticket_rows(engine) == before
