"""What Jess's own commands answer in its containers, as JSON on their last line."""

import json

from jess_host.doctor.facts import ApiRoute, Confined, FactUnavailableError, SendProbe


def parse_routes(text: str) -> list[ApiRoute]:
    """The routes `python -m jess routes` prints, as JSON on its last line."""
    lines = text.strip().splitlines()
    try:
        return [ApiRoute(item["method"], item["path"], bool(item["public"])) for item in json.loads(lines[-1])]
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the API didn't list its routes"
        raise FactUnavailableError(msg) from error


def parse_rules(text: str, of: str, *, may_be_none: bool = False) -> dict[str, bool]:
    """
    Whether each rule holds, as the commands that try them print it.

    They are `secrets write-rules`, `mail-rules`, `drive-rules`, `egress-rules`, `push-rules`, `sandbox-probe` and
    `home-probe`. No rule at all is no answer, unless there `may_be_none`: `{}` is one then.
    """
    try:
        rules = {str(name): holds is True for name, holds in json.loads(text.strip().splitlines()[-1]).items()}
    except IndexError, ValueError, AttributeError:
        rules = None
    if rules is None or (not rules and not may_be_none):
        msg = f"{of} didn't say which of its rules hold"
        raise FactUnavailableError(msg)
    return rules


def parse_send_probes(text: str) -> list[SendProbe]:
    """What `python -m jess send-probe` prints, as JSON on its last line."""
    try:
        found = json.loads(text.strip().splitlines()[-1])
        return [SendProbe(str(each["account"]), each["chosen"] is True, str(each["can_send"])) for each in found]
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the API didn't say whether a mailbox could send"
        raise FactUnavailableError(msg) from error


def parse_confined(text: str) -> Confined:
    """What `python -m jess confined` prints, as JSON on its last line."""
    try:
        found = json.loads(text.strip().splitlines()[-1])
        return Confined(tuple(map(str, found["through"])), tuple(map(str, found["environment"])))
    except (IndexError, ValueError, KeyError, TypeError) as error:
        msg = "the worker didn't say what the process that reads files could do"
        raise FactUnavailableError(msg) from error


def parse_settings(text: str) -> dict[str, str | None]:
    """What `python -m jess_sandbox check` prints: each setting, with what is wrong with it. None at all is no answer."""
    try:
        found = json.loads(text.strip().splitlines()[-1])
        settings = {str(name): None if wrong is None else str(wrong) for name, wrong in found.items()}
    except IndexError, ValueError, AttributeError:
        settings = {}
    if not settings:
        msg = "the sandbox didn't say which settings it runs with"
        raise FactUnavailableError(msg)
    return settings
