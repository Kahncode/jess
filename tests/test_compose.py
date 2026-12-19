"""The production Compose file's security layout, read without Docker. CI also checks the running stack."""

from pathlib import Path
from typing import Any

import pytest
import yaml

COMPOSE = Path(__file__).parents[1] / "deploy" / "compose.yaml"
JESS = {"migrate", "api", "worker"}  # the services of the jess image


@pytest.fixture(scope="module")
def services() -> dict[str, dict[str, Any]]:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def test_ports_are_published_on_localhost_only(services: dict[str, dict[str, Any]]) -> None:
    ports = [port for service in services.values() for port in service.get("ports", [])]
    assert ports
    assert all(port.startswith("127.0.0.1:") for port in ports)


def test_only_jess_reaches_postgres(services: dict[str, dict[str, Any]]) -> None:
    assert services["postgres"]["networks"] == ["database"]
    assert {name for name, service in services.items() if "database" in service["networks"]} == {"postgres", *JESS}


def test_the_api_and_the_worker_never_get_the_owners_password(services: dict[str, dict[str, Any]]) -> None:
    getters = {name for name, service in services.items() if "db_owner_password" in service.get("secrets", [])}
    assert getters == {"postgres", "migrate"}
