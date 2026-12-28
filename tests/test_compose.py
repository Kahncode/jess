"""The production Compose file's security layout, read without Docker. CI also checks the running stack."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from jess_host.install import layout

from jess_sandbox.checks import MOST_PROCESSES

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
    assert {name for name, service in services.items() if "database" in service.get("networks", [])} == {
        "postgres",
        *JESS,
    }


def test_the_api_and_the_worker_never_get_the_owners_password(services: dict[str, dict[str, Any]]) -> None:
    getters = {name for name, service in services.items() if "db_owner_password" in service.get("secrets", [])}
    assert getters == {"postgres", "postgres-restore", "migrate"}


def test_a_health_check_that_starts_python_waits_out_a_busy_server(services: dict[str, dict[str, Any]]) -> None:
    # Starting Python can take several seconds there, and an unhealthy container rolls an update back
    checks = [check for service in services.values() if (check := service.get("healthcheck", {})).get("test")]
    python = [check for check in checks if "python" in check["test"]]
    assert python
    assert all(check["timeout"] == "30s" for check in python)


def test_every_folder_and_secret_it_mounts_is_in_the_host_tools_layout(services: dict[str, dict[str, Any]]) -> None:
    # The installer and the updater create what that layout lists, and Docker creates nothing: it would stop the start
    sources = {mount["source"] for service in services.values() for mount in _mounts(service)}
    files = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["secrets"].values()

    assert {source.rsplit("}/", 1)[1] for source in sources} <= {spec.relative for spec in layout.FOLDERS}
    assert {file["file"].rsplit("}/", 1)[1] for file in files} <= {spec.relative for spec in layout.SECRETS}


def _mounts(service: dict[str, Any]) -> list[dict[str, Any]]:
    return [volume for volume in service.get("volumes", []) if isinstance(volume, dict)]


def test_only_secrets_mounts_the_vault_and_its_key(services: dict[str, dict[str, Any]]) -> None:
    holders = {
        name: {(mount["source"].rsplit("}/", 1)[1], mount.get("read_only", False)) for mount in _mounts(service)}
        for name, service in services.items()
        if any(mount["source"].endswith(("/vault", "/vault-key")) for mount in _mounts(service))
    }
    assert holders == {
        "secrets-key": {("vault", True), ("config/vault-key", False)},
        "secrets": {
            ("vault", False),
            ("config/vault-key", True),
            ("config/run-tokens", True),
            ("backups", True),
            ("backups/vault", False),
        },
        "secrets-rotate": {("vault", False), ("config/vault-key", False)},
        "secrets-fetch": {("vault", False), ("config/vault-key", True)},
    }
    for one_shot in ("secrets-key", "secrets-rotate"):
        assert "networks" not in services[one_shot]
        assert services[one_shot]["network_mode"] == "none"
    for asked_for in ("secrets-rotate", "secrets-fetch", "postgres-restore", "postgres-restore-test"):
        assert services[asked_for]["profiles"]  # never started with the stack
    assert services["secrets"]["networks"] == ["secrets", "secrets-internet", "egress-secrets"]


def test_the_database_s_backups_are_made_with_no_network_and_never_written_by_jess(
    services: dict[str, dict[str, Any]],
) -> None:
    writers = {
        name
        for name, service in services.items()
        for mount in _mounts(service)
        if mount["source"].endswith(("/backups/db", "/backups")) and not mount.get("read_only")
    }
    assert writers == {"postgres", "postgres-restore", "backups"}
    for offline in ("backups", "wal-g", "postgres-restore"):
        assert services[offline]["network_mode"] == "none"
    [files] = [mount for mount in _mounts(services["backups"]) if mount["source"].endswith("}/db")]
    assert files["read_only"]


def test_only_jess_reaches_what_you_bring_to_import(services: dict[str, dict[str, Any]]) -> None:
    """By its own mount, or by one of the whole folder, which no container has."""
    holders = {
        name
        for name, service in services.items()
        for mount in _mounts(service)
        if mount["source"].rstrip("/").endswith(("/imports", "}"))
    }
    assert holders == {"api", "worker"}


def test_only_jess_reaches_the_files_you_add(services: dict[str, dict[str, Any]]) -> None:
    holders = {
        (name, mount["source"].rsplit("}/", 1)[1])
        for name, service in services.items()
        for mount in _mounts(service)
        if mount["source"].endswith("/sources")
    }
    assert holders == {("api", "sources"), ("worker", "sources"), ("worker", "backups/sources")}


def test_the_restored_database_runs_on_the_same_postgresql(services: dict[str, dict[str, Any]]) -> None:
    assert services["postgres-restore"]["image"] == services["postgres"]["image"]


def test_the_database_restored_as_a_test_reaches_no_backup_no_password_and_no_network(
    services: dict[str, dict[str, Any]],
) -> None:
    tested = services["postgres-restore-test"]
    assert (_mounts(tested), tested["secrets"], tested["network_mode"]) == ([], [], "none")
    assert tested["image"] == services["postgres"]["image"]


def test_the_service_credential_goes_to_jess_and_secrets_only(services: dict[str, dict[str, Any]]) -> None:
    getters = {name for name, service in services.items() if "secrets_token" in service.get("secrets", [])}
    assert getters == {"api", "worker", "secrets"}
    assert {name for name, service in services.items() if "secrets" in service.get("networks", [])} == {
        "api",
        "worker",
        "secrets",
    }


def test_the_brain_reads_the_pages_writes_its_index_and_reaches_jess_alone(
    services: dict[str, dict[str, Any]],
) -> None:
    brain = services["brain"]
    assert (brain["networks"], brain["secrets"], brain["read_only"]) == (["brain"], ["brain_token"], True)
    assert "ports" not in brain
    assert "environment" not in brain
    assert {(mount["source"].rsplit("}/", 1)[1], mount.get("read_only", False)) for mount in _mounts(brain)} == {
        ("data", True),
        ("index", False),
    }
    for each in ("networks", "secrets"):
        name = {"networks": "brain", "secrets": "brain_token"}[each]
        assert {service for service, set_up in services.items() if name in set_up.get(each, [])} == {
            "api",
            "worker",
            "brain",
        }
    # What makes its folder again runs as root: on that folder alone, and with no network
    maker = services["brain-index"]
    assert [mount["source"].rsplit("}/", 1)[1] for mount in maker["volumes"]] == ["index"]
    assert (maker["network_mode"], maker["cap_drop"], maker["read_only"]) == ("none", ["ALL"], True)
    # Embeddings are asked of the API alone, and no container waits for the brain
    assert services["api"]["networks"]["brain"] == {"aliases": ["embeddings"]}
    assert not [name for name, service in services.items() if "brain" in service.get("depends_on", {})]
    networks = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["networks"]
    assert networks["brain"]["internal"] is True


def test_the_sandbox_mounts_nothing_of_yours_and_shares_its_networks_with_jess_alone(
    services: dict[str, dict[str, Any]],
) -> None:
    sandbox = services["sandbox"]
    assert not {"ports", "cap_add", "env_file"} & set(sandbox)
    # The proxy's certificate authority, which is public
    assert [(each["target"], each["read_only"]) for each in sandbox["volumes"]] == [("/etc/jess/ca", True)]
    assert (sandbox["secrets"], set(sandbox["environment"])) == (["sandbox_token"], {"JESS_SANDBOX_RUNS"})
    assert set(sandbox["networks"]) == {"sandbox", "jess-sandbox"}
    # What the container refuses to start above
    assert sandbox["deploy"]["resources"]["limits"]["pids"] == MOST_PROCESSES
    # No other container's user: what a run that got out could open is nobody's
    assert sandbox["user"] not in {service.get("user") for name, service in services.items() if name != "sandbox"}
    assert not [
        option for option in sandbox["security_opt"] if option.endswith(("seccomp=unconfined", "apparmor=unconfined"))
    ]
    assert {name for name, service in services.items() if "jess-sandbox" in service.get("networks", [])} == {
        "api",
        "worker",
        "sandbox",
    }
    assert {name for name, service in services.items() if "sandbox_token" in service.get("secrets", [])} == {
        "api",
        "worker",
        "sandbox",
    }
    networks = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["networks"]
    assert all(networks[name]["internal"] for name in sandbox["networks"])


def test_the_sandbox_s_way_out_shares_its_keys_with_nobody(services: dict[str, dict[str, Any]]) -> None:
    egress = services["egress"]
    assert (egress["networks"], egress["secrets"]) == (
        ["sandbox", "egress-secrets", "egress-internet"],
        ["egress_token"],
    )
    assert (egress["cap_drop"], egress["read_only"]) == (["ALL"], True)
    assert "ports" not in egress
    # Docker shows a container's environment
    assert "environment" not in egress
    assert "@sha256:" in egress["image"]
    holders = {
        (name, mount["source"].rsplit("/", 1)[1], mount.get("read_only", False))
        for name, service in services.items()
        for mount in _mounts(service)
        if mount["source"].endswith(("/egress-keys", "/run-tokens", "/sandbox-ca"))
    }
    assert holders == {
        ("egress-keys", "egress-keys", False),
        ("egress-keys", "run-tokens", False),
        ("egress-keys", "sandbox-ca", False),
        ("egress", "egress-keys", True),
        ("sandbox", "sandbox-ca", True),
        ("secrets", "run-tokens", True),
    }
    assert services["egress-keys"]["network_mode"] == "none"
    on_them = {
        network: {name for name, service in services.items() if network in service.get("networks", [])}
        for network in ("sandbox", "egress-secrets", "egress-internet")
    }
    assert on_them == {
        "sandbox": {"egress", "sandbox"},
        "egress-secrets": {"egress", "secrets"},
        "egress-internet": {"egress"},
    }
    assert {name for name, service in services.items() if "egress_token" in service.get("secrets", [])} == {
        "egress",
        "secrets",
    }


def test_a_stopped_run_s_way_out_closes_within_2_seconds() -> None:
    """The proxy uses an answer of `secrets` no longer than this. What it does then: test_egress_proxy."""
    config = yaml.safe_load((COMPOSE.parent / "egress" / "config.yaml").read_text(encoding="utf-8"))
    lasts = config["tenancy"]["config"]
    assert (lasts["fresh_for"], lasts["stale_for"]) == ("1s", "1s")
