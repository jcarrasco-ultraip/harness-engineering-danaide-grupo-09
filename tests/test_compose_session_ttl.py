from pathlib import Path
import re


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_api_compose_passes_session_ttl_from_host() -> None:
    compose_file = (PROJECT_ROOT / "compose.yaml").read_text()
    api_service = compose_file.split("\n  api:\n", 1)[1].split("\n  db_test:\n", 1)[0]
    api_environment = api_service.split("    environment:\n", 1)[1].split(
        "\n    depends_on:\n", 1
    )[0]

    assert re.search(
        r"(?m)^      MDA_SESSION_TTL_SECONDS: \$\{MDA_SESSION_TTL_SECONDS(?:[:-][^}]+)?\}$",
        api_environment,
    )
