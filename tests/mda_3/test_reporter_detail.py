import logging

from auth_helpers import session_for
from test_ticket_restart import running_api

from app.main import app

REPORTER = {"reporter_name": "synthetic-private-name", "reporter_contact": "synthetic-private-contact"}


def _check_detail(client, path, headers, expected):
    detail = client.get(path, headers=headers)
    assert detail.status_code == 200
    assert {field: detail.json()[field] for field in REPORTER} == expected


def _check_private(response):
    for key, value in REPORTER.items():
        assert key not in response.text
        assert value not in response.text


def test_r3_r4_r5_reporter_only_in_authorized_detail(ticket_sessions, agents, valid_ticket_payload):
    client, engine, headers = ticket_sessions
    owner = headers["cliente-10001"]
    support = headers["soporte-demo"]
    operations = session_for(engine, "operaciones-demo")
    created = client.post("/tickets", headers=owner, json={**valid_ticket_payload, **REPORTER})
    assert created.status_code == 201
    _check_private(created)
    path = f"/tickets/{created.json()['id']}"

    for action, payload in (
        ("assign", {"expected_assignee_id": None, "assignee_id": agents["soporte-demo"]}),
        ("assign", {"expected_assignee_id": agents["soporte-demo"], "assignee_id": agents["nivel-dos"]}),
        ("escalate", {"target_level": 2}),
    ):
        changed = client.post(f"{path}/{action}", headers=support, json=payload)
        assert changed.status_code == 200
        _check_private(changed)
        for reader in (owner, support):
            _check_detail(client, path, reader, REPORTER)
            listing = client.get("/tickets", headers=reader)
            assert listing.status_code == 200
            assert listing.json()["items"][0]["id"] == created.json()["id"]
            _check_private(listing)

    report = client.get("/reports/open-tickets-by-level", headers=operations)
    assert report.status_code == 200
    _check_private(report)
    foreign = headers["cliente-10002"]
    hidden = client.get(path, headers=foreign)
    missing = client.get("/tickets/9223372036854775807", headers=foreign)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json() == {"detail": {"code": "ticket_not_found"}}
    for credentials, status in (({}, 401), (operations, 403)):
        denied = client.get(path, headers=credentials)
        assert denied.status_code == status
        _check_private(denied)


def test_r6_reporter_absent_from_errors_and_logs(auth_context, client_headers, valid_ticket_payload, caplog):
    client, _ = auth_context
    caplog.set_level(logging.INFO)
    caplog.set_level(logging.DEBUG, logger="sqlalchemy.engine")
    payload = {**valid_ticket_payload, **REPORTER}
    created = client.post("/tickets", headers=client_headers, json=payload)
    assert created.status_code == 201
    _check_detail(client, f"/tickets/{created.json()['id']}", client_headers, REPORTER)
    rejected = client.post("/tickets", headers=client_headers, json={**payload, "description": ""})
    assert rejected.status_code == 422
    for value in REPORTER.values():
        assert value not in rejected.text + caplog.text


def test_r9_nulls_survive_restart(client_headers, support_headers, valid_ticket_payload):
    closed = dict.fromkeys(REPORTER)
    with running_api() as client:
        created = client.post("/tickets", headers=client_headers, json={**valid_ticket_payload, **REPORTER})
        assert created.status_code == 201
        path = f"/tickets/{created.json()['id']}"
        _check_detail(client, path, client_headers, REPORTER)
        response = client.post(f"{path}/close", headers=support_headers)
        assert response.status_code == 200
        _check_private(response)
        for reader in (client_headers, support_headers):
            _check_detail(client, path, reader, closed)

    with running_api() as client:
        for reader in (client_headers, support_headers):
            _check_detail(client, path, reader, closed)


def test_r3_r9_detail_contract_requires_nullable_reporter_fields():
    api = app.openapi()
    success = api["paths"]["/tickets/{id}"]["get"]["responses"]["200"]
    ref = success["content"]["application/json"]["schema"]["$ref"]
    detail = api["components"]["schemas"][ref.split("/")[-1]]
    for field in REPORTER:
        assert field in detail["required"]
        assert {item["type"] for item in detail["properties"][field]["anyOf"]} == {"string", "null"}
