from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryFile
import time

import httpx2
from auth_helpers import login_as
from sqlalchemy.engine import Engine


@contextmanager
def running_api(*, captured_logs: list[str] | None = None) -> Iterator[httpx2.Client]:
    with TemporaryFile(mode="w+t") as logs:
        # Keep the ephemeral listener reserved until Uvicorn inherits it.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            fd = listener.fileno()
            process = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--fd", str(fd)],
                cwd=Path(__file__).resolve().parents[1],
                env={**os.environ, "MDA_SESSION_TTL_SECONDS": "3600"},
                pass_fds=(fd,),
                stdout=logs,
                stderr=subprocess.STDOUT,
            )

        try:
            with httpx2.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False
            ) as client:
                deadline = time.monotonic() + 15
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        ready = client.get("/health/ready")
                    except httpx2.RequestError:
                        pass
                    else:
                        if ready.status_code == 200:
                            break
                    time.sleep(0.05)
                else:
                    logs.seek(0)
                    raise AssertionError(f"Uvicorn did not become ready:\n{logs.read()}")

                yield client
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if captured_logs is not None:
                logs.seek(0)
                captured_logs.append(logs.read())


def test_r16_ticket_survives_api_restart(
    seeded_auth_engine: Engine, valid_ticket_payload: dict[str, int | str]
) -> None:
    with running_api() as client:
        token = login_as(client, "cliente-10001", "MDA_SEED_PASSWORD_CLIENT_10001")
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post("/tickets", headers=headers, json=valid_ticket_payload)
        assert created.status_code == 201
        expected = created.json()
        assert set(expected) == (set(valid_ticket_payload) - {"reporter_name", "reporter_contact"}) | {
            "id", "created_at", "status", "assignee_id", "level"
        }

    # Leaving the first context stops and reaps its process. The database fixture
    # stays active, so the next process uses the same data and Bearer session.
    with running_api() as client:
        detail = client.get(f"/tickets/{expected['id']}", headers=headers)

    assert detail.status_code == 200, detail.text
    created_at = datetime.fromisoformat(expected["created_at"])
    assert detail.json() == {
        **valid_ticket_payload,
        **expected, "receipt_acknowledgment": "Recibimos tu solicitud.", "first_response": None, "closed_at": None,
        "first_response_breach_marked": False,
        "resolution_breach_marked": False,
        "sla": {
            "first_response": {
                "due_at": (created_at + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
                "status": "pendiente",
            },
            "resolution": {
                "due_at": (created_at + timedelta(hours=8)).isoformat().replace("+00:00", "Z"),
                "status": "pendiente",
            },
        },
    }
