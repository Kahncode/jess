"""The configuration you paste (tech §5.2): what is taken from it, and what can't run in the sandbox, said for each."""

import json
from typing import Any

import pytest

from jess.commands.mcp.local.configuration import read_configuration
from jess.commands.mcp.local.taken import Found, FoundOnTheWeb, NotAConfigurationError, Refused

KEY = "sk-invented-8c1e44aa91"
ADDRESS = "https://tools.example.com/mcp"


def read(server: dict[str, Any]) -> Found | FoundOnTheWeb | Refused:
    [found] = read_configuration(json.dumps({"mcpServers": {"Ledger": server}}))
    return found


@pytest.mark.parametrize(
    ("command", "arguments", "taken"),
    [
        ("uvx", ["ledger-tools"], ("python", "ledger-tools", "ledger-tools", None, ())),
        ("uvx", ["ledger-tools@1.2.0", "--fast"], ("python", "ledger-tools", "ledger-tools==1.2.0", None, ("--fast",))),
        ("uvx", ["--from", "ledger-tools", "serve"], ("python", "ledger-tools", "ledger-tools", "serve", ())),
        ("pipx", ["run", "ledger-tools"], ("python", "ledger-tools", "ledger-tools", None, ())),
        ("npx", ["-y", "@ledger/mcp@latest"], ("node", "@ledger/mcp", "@ledger/mcp", None, ())),
        ("C:\\node\\npx.cmd", ["ledger@^2.1.0"], ("node", "ledger", "ledger@^2.1.0", None, ())),
        ("pnpm", ["dlx", "ledger"], ("node", "ledger", "ledger", None, ())),
        ("cmd", ["/c", "npx", "ledger"], ("node", "ledger", "ledger", None, ())),
    ],
)
def test_the_package_is_taken_from_the_ways_others_start_it(
    command: str, arguments: list[str], taken: tuple[object, ...]
) -> None:
    found = read({"command": command, "args": arguments})
    assert isinstance(found, Found)
    assert (found.ecosystem, found.package, found.asked, found.program, found.arguments) == taken


@pytest.mark.parametrize(
    ("server", "why"),
    [
        ({"url": "http://tools.example.com/mcp"}, "on_the_web"),
        ({"url": "https://192.168.1.4/mcp"}, "on_the_web"),
        ({"url": "https://tools.example.com/mcp?token=abc123"}, "key_in_command"),
        ({"url": ADDRESS, "headers": {"X-Key": KEY, "X-Team": "7"}}, "too_many"),
        ({"command": "docker", "args": ["run", "ledger"]}, "docker"),
        ({"command": "python", "args": ["/home/me/server.py"]}, "your_files"),
        ({"command": "uvx", "args": ["files", "/home/me/Documents"]}, "your_files"),
        ({"command": "npx", "args": ["files", "--root=~/notes"]}, "your_files"),
        ({"command": "npx", "args": ["files"], "env": {"ROOT": "C:\\Users\\me"}}, "your_files"),
        ({"command": "uvx", "args": ["git+https://example.com/ledger"]}, "unknown_command"),
        ({"command": "npx", "args": ["ledger", f"--token={KEY}"]}, "key_in_command"),
        ({"command": "ledger-server"}, "unknown_command"),
        ({"command": "uvx", "args": ["ledger"], "env": {f"K{n}_KEY": "a" for n in range(6)}}, "too_many"),
    ],
)
def test_what_can_not_run_here_is_said(server: dict[str, Any], why: str) -> None:
    assert read(server) == Refused("Ledger", why)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("headers", "header", "prefix", "key"),
    [
        ({}, "Authorization", "Bearer ", None),
        ({"Authorization": f"Bearer {KEY}"}, "Authorization", "Bearer ", KEY),
        ({"X-Api-Key": "plain words"}, "X-Api-Key", "", "plain words"),
        ({"Authorization": "Bearer <your token>"}, "Authorization", "Bearer ", ""),
    ],
)
def test_of_one_on_the_web_its_address_and_its_key_are_taken(
    headers: dict[str, str], header: str, prefix: str, key: str | None
) -> None:
    found = read({"type": "http", "url": ADDRESS, "headers": headers})
    assert found == FoundOnTheWeb("Ledger", ADDRESS, header, prefix, key)
    assert KEY not in repr(found)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--api-key=abc123def456"],
        ["--api-key", "abc123def456ghi789"],
        ["--verbose", "--password", "hunter2pw", "--fast"],
        ["LEDGER_TOKEN=abc123"],
        ["postgresql://me:hunter2pw@db.example.com/ledger"],
        ["--url=https://api.example.com/v1?access_token=abc123"],
        ["--header", "Authorization: Bearer abc123"],
        ["--header", "X-Api-Key:abc123"],
        ["--config", '{\\"apiKey\\": \\"abc123\\"}'],
    ],
)
def test_a_key_in_an_argument_is_refused(arguments: list[str]) -> None:
    assert read({"command": "npx", "args": ["ledger", *arguments]}) == Refused("Ledger", "key_in_command")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value",
    [
        '{"Authorization": "Bearer ntn_abc123"}',
        '{"X-Api-Key": "abc123"}',
        "https://api.example.com/v1?token=abc123def456",
        f"https://api.example.com/{KEY}/v1",
        "Server=db.example.com;Password=hunter2pw",
        "ledger at postgresql://me:hunter2pw@db.example.com/ledger",
    ],
)
def test_a_key_inside_a_longer_variable_is_refused(value: str) -> None:
    """A placeholder for the whole would leave the server nothing it can use."""
    found = read({"command": "npx", "args": ["ledger"], "env": {"LEDGER_SETTINGS": value}})
    assert found == Refused("Ledger", "key_in_command")  # type: ignore[arg-type]


def test_what_only_looks_a_little_like_a_key_is_kept() -> None:
    arguments = ["--api-key", "--max-tokens", "4000", "--enable-experimental-ledger-v2-support", "--token="]
    environment = {"SITE": "https://skyline-tools.example.com:8443/v1?author=me&page=2", "DEBUG": "ledger:auth:*"}
    environment |= {"PATH": "/usr/bin"}
    found = read({"command": "npx", "args": ["ledger", *arguments], "env": environment})
    assert isinstance(found, Found)
    assert (list(found.arguments), found.variables, found.keys) == (arguments, environment, {})


def test_keys_are_told_from_the_rest_and_its_hosts_are_those_it_names() -> None:
    environment = {
        "LEDGER_API_KEY": KEY,
        "LEDGER_TOKEN": "<your token here>",
        "PLAIN": KEY,
        "HEADER": "Bearer abc123",
        "LEDGER_URL": "https://api.example.com/v1",
        "LANGUAGE": "en",
    }
    found = read({"command": "uvx", "args": ["ledger", "--api=https://eu.example.com"], "env": environment})
    assert isinstance(found, Found)
    # An example's value is none: you type it in
    assert found.keys == {"LEDGER_API_KEY": KEY, "LEDGER_TOKEN": "", "PLAIN": KEY, "HEADER": "Bearer abc123"}
    assert found.variables == {"LEDGER_URL": "https://api.example.com/v1", "LANGUAGE": "en"}
    assert set(found.hosts) == {"eu.example.com", "api.example.com"}
    assert KEY not in repr(found)


@pytest.mark.parametrize("text", ["", "ledger", "[]", "{}", '{"mcpServers": {}}', "[" * 5000])
def test_what_is_no_configuration_is_refused(text: str) -> None:
    with pytest.raises(NotAConfigurationError):
        read_configuration(text)
