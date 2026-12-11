"""Check the resolved service configuration with Docker Compose."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ComposeConfigTests(unittest.TestCase):
    def test_api_receives_configured_session_ttl(self) -> None:
        services = self._compose_services({**os.environ, "MDA_SESSION_TTL_SECONDS": "90"})
        self.assertEqual(services["api"]["environment"].get("MDA_SESSION_TTL_SECONDS"), "90")

    def test_postgres_healthchecks_wait_for_tcp(self) -> None:
        services = self._compose_services(os.environ.copy())
        for service_name in ("db", "db_test"):
            with self.subTest(service=service_name):
                mode, *command = services[service_name]["healthcheck"]["test"]
                if mode == "CMD-SHELL":
                    command = shlex.split(command[0])
                self.assertIn(("-h", "127.0.0.1"), list(zip(command, command[1:])))

    def _compose_services(self, environment: dict[str, str]) -> dict:
        result = subprocess.run(
            [
                "docker", "compose", "--file", "compose.yaml", "--profile", "test",
                "config", "--format", "json",
            ],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )
        return json.loads(result.stdout)["services"]


if __name__ == "__main__":
    unittest.main()
