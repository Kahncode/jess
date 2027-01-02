"""
What `jess` and the `secrets` container say to each other about effects (tech §1.5): what a request does, what you allowed.

An effect leaves only with a grant, which your yes to a card made, or by a rule of yours that covers it. One that touches
only you and can be undone also leaves for a run that answers your message (D119). `jess` decides, and says why
(`Claim`); `secrets` checks it again against its own copy of your grants and rules, with the same `rule_for`.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BeforeValidator, Field, StringConstraints

from shared.calendar_contract import EventChange
from shared.drive_contract import FileChange
from shared.mail_contract import MailChange, MailSend
from shared.reply_contract import AutoReply
from shared.secrets_contract import Connection, Data
from shared.tool_use import ToolUse

# Of one yes
MOST_USES = 500
# The `error` code of an effect nothing allows
EFFECT_NOT_ALLOWED = "effect_not_allowed"


class Level(StrEnum):
    """The trust ladder (features §9). Stored: never rename one."""

    ASK = "ask"
    TELL = "tell"
    SILENT = "silent"


# The strictest first
LADDER = (Level.ASK, Level.TELL, Level.SILENT)


def address_key(address: object) -> object:
    """
    One address, however it is written: a rule for `Marta@example.com` is one for `marta@example.com`.

    Lower case, not `casefold`, which makes one of two domains: `straße.example` and `strasse.example`.
    """
    return address.strip().lower() if isinstance(address, str) else address


ActionName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$", max_length=80)]
Address = Annotated[str, BeforeValidator(address_key), StringConstraints(min_length=1, max_length=320)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Target = Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class TrustRule(Data):
    """What you allow, or want to be asked: an action of a connection in a space, optionally for one recipient."""

    connection: Connection
    action: ActionName
    space: UUID
    recipient: Address | None = None
    level: Level


class TrustRules(Data):
    """Every rule of the user, in the place of those before."""

    user: UUID
    rules: list[TrustRule]


class Grant(Data):
    """Your yes to one exact action, once, until it expires."""

    id: UUID
    user: UUID
    connection: Connection
    action: ActionName
    # Of the action with all its arguments, its target and the target's version
    digest: Digest
    target: Target
    version: str | None
    # Of an event of yours: the one change it is for
    event: EventChange | None = None
    # Of where emails are: the one change it is for
    mail: MailChange | None = None
    # The one email it lets out
    send: MailSend | None = None
    # The automatic reply, as it leaves it
    reply: AutoReply | None = None
    # To a file: the one change it is for
    file: FileChange | None = None
    # The one use of a connected server's tool it lets out
    tool: ToolUse | None = None
    # In place of one, all the uses of a tool one yes is for: each request names its own, and each goes out once
    uses: Annotated[tuple[ToolUse, ...], Field(max_length=MOST_USES)] = ()
    expires_at: AwareDatetime


class Claim(Data):
    """The effect a request makes, as code declared it, and what allows it."""

    action: ActionName
    space: UUID
    target: Target
    # The target's version it is for; None: it makes something new
    version: str | None
    digest: Digest
    # What it changes of an event of yours, which `secrets` compares with the request
    event: EventChange | None = None
    # What it changes of where emails are, compared in the same way
    mail: MailChange | None = None
    # The email it sends, compared in the same way
    send: MailSend | None = None
    # The automatic reply as it leaves it, compared in the same way
    reply: AutoReply | None = None
    # What it changes of a file, compared in the same way
    file: FileChange | None = None
    # The tool of a connected server it uses, compared in the same way
    tool: ToolUse | None = None
    recipients: tuple[Address, ...] = ()
    reaches_others: bool
    undoable: bool
    # Its run read something someone else may have written
    tainted: bool
    # Its run answers a message of yours
    answers_you: bool
    grant: UUID | None = None


def named(rules: Iterable[TrustRule], connection: str, claim: Claim) -> bool:
    """Whether a rule of its own allows each recipient: the only way a tainted run reaches someone without a card."""
    allowed = {
        rule.recipient for rule in _about(rules, connection, claim) if rule.recipient and rule.level is not Level.ASK
    }
    return bool(claim.recipients) and allowed.issuperset(claim.recipients)


def rule_for(rules: Iterable[TrustRule], connection: str, claim: Claim) -> TrustRule | None:
    """
    The rule that decides, None when none covers the whole action.

    A recipient's own rule comes before the one for everyone. With several recipients the strictest decides, and a rule
    that covers only some of them allows nothing.
    """
    about = {rule.recipient: rule for rule in _about(rules, connection, claim)}
    if not claim.recipients:
        return about.get(None)
    each = [about.get(recipient, about.get(None)) for recipient in claim.recipients]
    found = sorted((rule for rule in each if rule is not None), key=lambda rule: LADDER.index(rule.level))
    if not found or (len(found) < len(each) and found[0].level is not Level.ASK):
        return None
    return found[0]


def _about(rules: Iterable[TrustRule], connection: str, claim: Claim) -> list[TrustRule]:
    asked = connection, claim.action, claim.space
    return [rule for rule in rules if (rule.connection, rule.action, rule.space) == asked]


def goes_unseen(rules: Iterable[TrustRule], connection: str, claim: Claim) -> bool:
    """Whether it may run without a card: by a rule (D120), or as D119 lets a run that answers you."""
    rules = list(rules)
    if (rule := rule_for(rules, connection, claim)) is not None:
        return rule.level is not Level.ASK and (
            not claim.tainted or not claim.reaches_others or named(rules, connection, claim)
        )
    return claim.answers_you and claim.undoable and not claim.reaches_others and not claim.recipients
