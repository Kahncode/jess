"""The configuration you paste (tech §5.2): what is taken from it, and what can't run in the sandbox, said for each."""

import json
from typing import Any

import pytest

from jess.commands.mcp.local.configuration import Found, NotAConfigurationError, Refused, read_configuration

KEY = "sk-invented-8c1e44aa91"


def read(server: dict[str, Any]) -> Found | Refused:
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
        ({"url": "https://tools.example.com/mcp"}, "on_the_web"),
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


def test_keys_are_told_from_the_rest_and_its_hosts_are_those_it_names() -> None:
    environment = {
        "LEDGER_API_KEY": KEY,
        "LEDGER_TOKEN": "<your token here>",
        "PLAIN": KEY,
        "LEDGER_URL": "https://api.example.com/v1",
        "LANGUAGE": "en",
    }
    found = read({"command": "uvx", "args": ["ledger", "--api=https://eu.example.com"], "env": environment})
    assert isinstance(found, Found)
    # An example's value is none: you type it in
    assert found.keys == {"LEDGER_API_KEY": KEY, "LEDGER_TOKEN": "", "PLAIN": KEY}
    assert found.variables == {"LEDGER_URL": "https://api.example.com/v1", "LANGUAGE": "en"}
    assert set(found.hosts) == {"eu.example.com", "api.example.com"}
    assert KEY not in repr(found)


@pytest.mark.parametrize("text", ["", "ledger", "[]", "{}", '{"mcpServers": {}}', "[" * 5000])
def test_what_is_no_configuration_is_refused(text: str) -> None:
    with pytest.raises(NotAConfigurationError):
        read_configuration(text)
