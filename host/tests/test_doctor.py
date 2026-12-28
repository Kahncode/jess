"""`jess doctor --security` on a fake host: plain data, so the checks run without Docker and without the system."""

import io
import json
from dataclasses import replace
from pathlib import Path

import pytest
from fake_doctor_host import ADDRESS, GID, KEY_FILE, MASTER_KEY, ROOT, SECRET, UID, VAULT, FakeHost, safe_host
from jess_host.doctor.facts import ApiRoute, Confined, Container, Listener, PathInfo, PublishedPort, SendProbe
from jess_host.doctor.run import doctor


def run(host: FakeHost) -> tuple[int, dict[str, dict[str, str]]]:
    out = io.StringIO()
    code = doctor(root=ROOT, project="jess", host=host, as_json=True, out=out)
    return code, {result["id"]: result for result in json.loads(out.getvalue())["results"]}


def statuses(results: dict[str, dict[str, str]]) -> dict[str, str]:
    return {result_id: result["status"] for result_id, result in results.items()}


def test_a_safe_server_passes() -> None:
    host = safe_host()
    code, results = run(host)
    assert code == 0
    assert set(statuses(results).values()) == {"pass"}
    # Each route that needs a session was called without one, a write with what a browser's write carries
    assert [(method, url) for method, url, _ in host.asked] == [
        ("GET", "http://127.0.0.1:8080/api/spaces"),
        ("DELETE", "http://127.0.0.1:8080/api/spaces/00000000-0000-0000-0000-000000000000"),
    ]
    write = host.asked[1][2]
    assert (write["Origin"], write["X-Jess-CSRF"], "Cookie" in write) == (ADDRESS, "1", False)
    assert write["Idempotency-Key"]


@pytest.mark.parametrize("line", ["", "JESS_ADDRESS=http://jess.example.ts.net\n", "JESS_ADDRESS=https://\n"])
def test_an_address_that_isnt_https_fails(line: str) -> None:
    host = safe_host()
    env = ROOT / "config" / ".env"
    host.files[env] = host.files[env].replace(f"JESS_ADDRESS={ADDRESS}\n", line)
    code, results = run(host)
    assert code == 1
    assert results["address"]["status"] == "failure"


@pytest.mark.parametrize(
    ("route", "answer"),
    [
        (ApiRoute("GET", "/api/spaces", public=False), 200),
        (ApiRoute("DELETE", "/api/spaces/{space_id}", public=False), 404),
        (ApiRoute("GET", "/api/brain", public=True), None),
    ],
)
def test_an_api_route_open_without_a_session_fails(route: ApiRoute, answer: int | None) -> None:
    host = safe_host()
    host.routes = [r for r in host.routes if r.path != route.path] + [route]
    if answer is not None:
        host.answers[
            f"{route.method} http://127.0.0.1:8080{route.path.replace('{space_id}', '0' * 8 + '-0000' * 3 + '-' + '0' * 12)}"
        ] = answer
    code, results = run(host)
    assert code == 1
    assert results[f"api-sessions:{route.method} {route.path}"]["status"] == "failure"
    assert "api-sessions" not in results


def test_a_jess_port_on_all_interfaces_fails() -> None:
    host = safe_host()
    host.running[0] = replace(host.running[0], ports=(PublishedPort("0.0.0.0", 8080, "8080/tcp"),))  # noqa: S104
    host.sockets.append(Listener("0.0.0.0", 8080, "docker-proxy"))  # noqa: S104
    code, results = run(host)
    assert code == 1
    assert results["listeners:jess:8080"]["status"] == "failure"
    assert "all interfaces" in results["listeners:jess:8080"]["message"]
    # The same socket isn't reported a second time as another program's
    assert "listeners:other:8080" not in results


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "203.0.113.7"])  # noqa: S104
def test_another_program_listening_publicly_only_warns(address: str) -> None:
    host = safe_host()
    host.sockets.append(Listener(address, 22, "sshd"))
    code, results = run(host)
    assert code == 0
    assert results["listeners:other:22"]["status"] == "warning"


@pytest.mark.parametrize(
    ("info", "cause"),
    [
        (PathInfo(UID, GID, 0o40770, is_dir=True), "setgid"),
        (PathInfo(UID, GID, 0o42775, is_dir=True), "other users"),
        (PathInfo(UID, GID, 0o42750, is_dir=True), "group can't"),
        (PathInfo(0, GID, 0o42770, is_dir=True), "UID 0"),
        (PathInfo(UID, 0, 0o42770, is_dir=True), "GID 0"),
    ],
)
def test_a_shared_folder_with_the_wrong_owner_or_mode_fails(info: PathInfo, cause: str) -> None:
    host = safe_host()
    host.paths[ROOT / "data"] = info
    code, results = run(host)
    assert code == 1
    assert results["shared-folders:data"]["status"] == "failure"
    assert cause in results["shared-folders:data"]["message"]
    assert results["shared-folders:backups"]["status"] == "pass"


def test_a_missing_shared_folder_fails() -> None:
    host = safe_host()
    del host.paths[ROOT / "workspaces"]
    code, results = run(host)
    assert code == 1
    assert results["shared-folders:workspaces"]["status"] == "failure"


@pytest.mark.parametrize(
    ("path", "info"),
    [
        (VAULT, None),
        (VAULT, PathInfo(UID, GID, 0o100700, is_dir=False)),
        (VAULT, PathInfo(0, GID, 0o40700, is_dir=True)),
        (VAULT, PathInfo(UID, GID, 0o40710, is_dir=True)),
        (VAULT, PathInfo(UID, GID, 0o40701, is_dir=True)),
        (VAULT, PathInfo(UID, GID, 0o40500, is_dir=True)),
        (KEY_FILE, None),
        (KEY_FILE, PathInfo(UID, GID, 0o100400, is_dir=False, is_link=True)),
        (KEY_FILE, PathInfo(UID, GID, 0o10400, is_dir=False)),  # a FIFO
        (KEY_FILE, PathInfo(0, GID, 0o100400, is_dir=False)),
        (KEY_FILE, PathInfo(UID, GID, 0o100440, is_dir=False)),
        (KEY_FILE, PathInfo(UID, GID, 0o100404, is_dir=False)),
        (KEY_FILE, PathInfo(UID, GID, 0o100000, is_dir=False)),
    ],
)
def test_a_vault_or_a_key_open_to_others_or_not_what_it_should_be_fails(path: Path, info: PathInfo | None) -> None:
    host = safe_host()
    if info is None:
        del host.paths[path]
    else:
        host.paths[path] = info
    code, results = run(host)
    assert code == 1
    failed = {result_id for result_id, status in statuses(results).items() if status == "failure"}
    assert failed == {"vault-folder" if path == VAULT else "vault-key"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DATABASE__URL", f"postgresql://jess_app:{SECRET}@postgres/jess"),  # a known secret's value, under any name
        ("SOME_VALUE", MASTER_KEY),
        ("SOME_URL", "https://user:hunter22@example.com/"),  # a URL with a password
        ("UPDATER_TOKEN", "an-invented-token"),  # a name that says it's a secret
        ("VAULT__KEY", "an-invented-key"),
    ],
)
def test_a_secret_in_an_environment_variable_fails(name: str, value: str) -> None:
    host = safe_host()
    api = host.running[0]
    host.running[0] = replace(api, environment={**api.environment, name: value})
    code, results = run(host)
    assert code == 1
    result = results["environment-secrets:jess-api-1"]
    assert result["status"] == "failure"
    assert name in result["message"]
    assert value not in json.dumps(results)


def test_where_a_secret_is_mounted_is_not_a_secret() -> None:
    host = safe_host()
    host.running[0] = Container("jess-api-1", {"POSTGRES_PASSWORD_FILE": "/run/secrets/db_owner_password"})
    _, results = run(host)
    assert results["environment-secrets:jess-api-1"]["status"] == "pass"


CREDENTIALS = {
    "GOCSPX" + "-" + "a1B2" * 7: "google-credentials",
    "ya29" + "." + "a0Ab" * 10: "google-credentials",
    "1//0" + "3dEf" * 10: "google-credentials",
    "AIza" + "Sy4_-" * 7: "google-credentials",
    "sk-or" + "-v1-" + "0f1e" * 16: "model-credentials",
}


@pytest.mark.parametrize(("credential", "check"), CREDENTIALS.items())
def test_a_credential_outside_the_vault_fails_and_is_not_repeated(credential: str, check: str) -> None:
    def place(host: FakeHost, where: str) -> None:
        if where == "environment":
            host.running[0] = replace(host.running[0], environment={"NOTE": credential})
        elif where == "log":
            host.logged["jess-api-1"] = f"GET /oauth?x={credential} 200"
        elif where == "notes.txt":
            host.files[ROOT / "config" / "notes.txt"] = f"google: {credential}"
        else:
            host.files[ROOT / "data" / "theme" / "live" / "theme.css"] = f"/* {credential} */"

    for where in ("environment", "log", "notes.txt", "theme.css"):
        host = safe_host()
        place(host, where)
        code, results = run(host)
        found = results[check]
        assert (code, found["status"], where in found["message"]) == (1, "failure", True)
        assert credential not in json.dumps(results)


def test_a_broken_rule_for_writing_to_the_calendars_fails_and_is_named() -> None:
    host = safe_host()
    host.rules["inviting a guest"] = False
    code, results = run(host)
    found = results["calendar-writes"]
    assert (code, found["status"], "inviting a guest" in found["message"]) == (1, "failure", True)
    assert "emailing guests" not in found["message"]


@pytest.mark.parametrize(
    ("chosen", "can_send", "status"),
    [
        (False, "no", "pass"),
        (False, "yes", "failure"),
        (False, "not_verified", "warning"),
        (True, "yes", "pass"),
    ],
)
def test_a_sign_in_that_could_send_without_your_choice_fails_and_is_named(
    chosen: bool,  # noqa: FBT001
    can_send: str,
    status: str,
) -> None:
    host = safe_host()
    host.probes = [SendProbe("Google, personal account", chosen, can_send)]
    code, results = run(host)
    found = results["mail-sending"]
    assert (code, found["status"]) == (int(status == "failure"), status)
    assert ("Google, personal account" in found["message"]) == (status != "pass")


def test_a_rule_for_mail_that_doesnt_hold_fails() -> None:
    host = safe_host()
    host.mail |= {"an email deleted": False}
    code, results = run(host)
    found = results["mail-writes"]
    assert (code, found["status"], "an email deleted" in found["message"]) == (1, "failure", True)
    assert "without your yes" not in found["message"]


@pytest.mark.parametrize("found", [Confined(("a TCP socket",), ()), Confined((), ("LC_CTYPE", "DB_PASSWORD"))])
def test_a_process_that_reads_files_and_can_get_out_fails(found: Confined) -> None:
    host = safe_host()
    host.parser = found
    code, results = run(host)
    assert (code, results["file-reading"]["status"]) == (1, "failure")
    assert (*found.through, "DB_PASSWORD")[0] in results["file-reading"]["message"]


@pytest.mark.parametrize(
    "setting",
    [
        {"GOOGLE__ADDRESS": "http://elsewhere.example"},
        {"google": '{"address": "http://elsewhere.example"}'},
        {"OPENROUTER__ADDRESS": "http://elsewhere.example"},
        {"APP_ENVIRONMENT": "test"},
        {"CONFIG_YAML_PATH": "/srv/jess/data/config.yaml"},
    ],
)
def test_a_setting_that_can_send_credentials_elsewhere_fails(setting: dict[str, str]) -> None:
    host = safe_host()
    host.running.append(Container("jess-secrets-1", setting))
    code, results = run(host)
    found = results["google-address"]
    assert (code, found["status"]) == (1, "failure")
    assert f"jess-secrets-1 ({next(iter(setting))})" in found["message"]


def test_what_cant_be_read_fails_and_the_other_checks_still_run() -> None:
    host = safe_host()
    host.running.clear()  # Jess isn't running: its ports and environments can't be checked
    del host.files[ROOT / "config" / ".env"]
    code, results = run(host)
    assert code == 1
    assert statuses(results) == {
        "shared-folders": "failure",
        "vault-folder": "failure",
        "vault-key": "failure",
        "listeners": "failure",
        "environment-secrets": "failure",
        "google-credentials": "failure",
        "model-credentials": "failure",
        "brain": "failure",
        "sandbox": "failure",
        "egress": "failure",
        "calendar-writes": "failure",
        "mail-sending": "failure",
        "mail-writes": "failure",
        "file-reading": "failure",
        "google-address": "failure",
        "address": "failure",
        "api-sessions": "failure",
    }
