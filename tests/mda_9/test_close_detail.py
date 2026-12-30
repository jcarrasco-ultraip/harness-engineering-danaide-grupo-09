import pytest
from auth_helpers import login_as


@pytest.mark.parametrize("answered", [False, True])
def test_r8_detail_shows_closure_only_to_authorized_readers(auth_context, valid_ticket_payload, answered):
    client, _ = auth_context
    owner = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
    support = login_as(client, "soporte-demo", "MDA_SEED_PASSWORD_SUPPORT")
    owner_headers = {"Authorization": f"Bearer {owner}"}
    support_headers = {"Authorization": f"Bearer {support}"}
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

    other = login_as(client, "cliente-10002", "MDA_SEED_PASSWORD_CLIENT_10002")
    other_headers = {"Authorization": f"Bearer {other}"}
    foreign = client.get(path, headers=other_headers)
    missing = client.get(f"/tickets/{2**63 - 1}", headers=other_headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content

    operations = login_as(client, "operaciones-demo", "MDA_SEED_PASSWORD_OPERATIONS")
    denied = client.get(path, headers={"Authorization": f"Bearer {operations}"})
    assert denied.status_code == 403
    assert denied.json() == {"detail": {"code": "forbidden"}}
