import pytest
from auth_helpers import session_headers


@pytest.mark.parametrize("answered", [False, True])
def test_r8_detail_shows_closure_only_to_authorized_readers(auth_context, valid_ticket_payload, answered):
    client, engine = auth_context
    sessions = session_headers(engine, ("cliente-10001", "cliente-10002", "soporte-demo", "operaciones-demo"))
    owner_headers = sessions["cliente-10001"]
    support_headers = sessions["soporte-demo"]
    created = client.post("/tickets", headers=owner_headers, json=valid_ticket_payload)
    assert created.status_code == 201
    ticket = created.json()
    assert "closed_at" not in ticket
    path = f"/tickets/{ticket['id']}"

    for headers in (owner_headers, support_headers):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        assert detail.json()["closed_at"] is None

    first_response = None
    if answered:
        reply = client.post(f"{path}/first-response", headers=support_headers, json={"text": "Acceso restablecido."})
        assert reply.status_code == 201
        first_response = reply.json()

    closed = client.post(f"{path}/close", headers=support_headers)
    assert closed.status_code == 200
    for headers in (owner_headers, support_headers):
        detail = client.get(path, headers=headers)
        assert detail.status_code == 200
        assert detail.json()["status"] == "cerrado"
        assert detail.json()["first_response"] == first_response
        assert detail.json()["closed_at"] == closed.json()["closed_at"]

    listed = client.get("/tickets", headers=owner_headers)
    assert listed.status_code == 200
    assert listed.json()["items"] == [{
        **ticket,
        "status": "cerrado",
        "first_response_breach_marked": False,
        "resolution_breach_marked": False,
    }]

    other_headers = sessions["cliente-10002"]
    foreign = client.get(path, headers=other_headers)
    missing = client.get(f"/tickets/{2**63 - 1}", headers=other_headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content

    denied = client.get(path, headers=sessions["operaciones-demo"])
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
