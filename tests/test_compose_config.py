"""Check the resolved service configuration with Docker Compose."""

import json
import os
from pathlib import Path
import subprocess
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class ComposeConfigTests(unittest.TestCase):
    def test_api_receives_configured_session_ttl(self) -> None:
        result = subprocess.run(
            ["docker", "compose", "--file", "compose.yaml", "config", "--format", "json"],
            cwd=PROJECT_ROOT,
            env={**os.environ, "MDA_SESSION_TTL_SECONDS": "90"},
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        )

        api_environment = json.loads(result.stdout)["services"]["api"]["environment"]
        self.assertEqual(api_environment.get("MDA_SESSION_TTL_SECONDS"), "90")


if __name__ == "__main__":
    unittest.main()
