"""
The four templates of a decision card (features §9b, tech §1.16): choose, approve, confirm and fill in.

Each has one schema for its payload and one for its answer. A payload holds data and text only: plain text, which the
app shows as text, and Markdown, which may hold no HTML. Never markup, styles or component names: an unknown field is
refused (D48). An approval's payload is built by code from the real action (`jess.commands.decisions.kinds`).
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

# The start of an HTML tag, comment or declaration: `<b`, `</b`, `<!--`, `<?`
_HTML = re.compile(r"<\s*/?\s*[A-Za-z!?]")


def _no_html(text: str) -> str:
    if _HTML.search(text):
        msg = "Markdown only: HTML isn't allowed"
        raise ValueError(msg)
    return text


# Shown as text, never as markup or Markdown
PlainText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# The question itself (voice: under 60 characters, held to 120 here)
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Markdown = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000), AfterValidator(_no_html)
]
OptionKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9_-]{0,39}$")]


class Template(StrEnum):
    CHOOSE = "choose"
    APPROVE = "approve"
    CONFIRM = "confirm"
    FILL_IN = "fill_in"


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Option(_Data):
    key: OptionKey
    label: PlainText
    suggested: bool = False


class ChoosePayload(_Data):
    """A question with two to four options, each a full answer; one may be suggested."""

    template: Literal[Template.CHOOSE] = Template.CHOOSE
    title: Title
    line: Markdown | None = None
    options: Annotated[list[Option], Field(min_length=2, max_length=4)]
    # What ticking "Don't ask again" allows, in its exact words: it goes with the suggested option. None: it isn't offered
    tick: PlainText | None = None

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if len({option.key for option in self.options}) != len(self.options):
            msg = "Each option has its own key"
            raise ValueError(msg)
        if sum(option.suggested for option in self.options) > 1:
            msg = "One option is suggested at most"
            raise ValueError(msg)
        if self.tick is not None and self.suggested is None:
            msg = "A tick goes with the option that is suggested"
            raise ValueError(msg)
        return self

    @property
    def suggested(self) -> str | None:
        return next((option.key for option in self.options if option.suggested), None)


class ConfirmPayload(_Data):
    """A yes or no question, each side with its own label: "Plan in Lisbon time · Keep home time"."""

    template: Literal[Template.CONFIRM] = Template.CONFIRM
    title: Title
    line: Markdown | None = None
    yes_label: PlainText
    no_label: PlainText


class FillInField(_Data):
    label: PlainText
    kind: Literal["text", "number", "date"]
    unit: PlainText | None = None


class FillInPayload(_Data):
    """A question answered by one value: Jess asks one thing per card."""

    template: Literal[Template.FILL_IN] = Template.FILL_IN
    title: Title
    line: Markdown | None = None
    field: FillInField


class Fact(_Data):
    """A fact of the action: "To", "marta@example.com". The real value, never a summary."""

    label: PlainText
    value: PlainText
    # Code's own words under it: "You've never written to this address."
    note: Annotated[str, StringConstraints(min_length=1, max_length=600)] | None = None


class Piece(_Data):
    """A part of an address, as it is written. `differs`: what to look at in it."""

    text: Annotated[str, StringConstraints(min_length=1, max_length=320)]
    differs: bool = False


class Compared(_Data):
    """An address and what it is: "Anna's usual address"."""

    label: PlainText
    value: Annotated[list[Piece], Field(min_length=1, max_length=8)]


class LargeWarning(_Data):
    """Someone may be trying to trick you (D133): what is wrong, the two values one above the other, and why it matters."""

    wrong: PlainText
    compare: Annotated[list[Compared], Field(min_length=1, max_length=2)]
    why: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    # "Send to the usual address": the same action, to the address you know. None: there is none to send it to
    usual_label: PlainText | None = None


class ApprovePayload(_Data):
    """An action waiting for a yes, written whole by code from the action itself: no sentence comes from a model."""

    template: Literal[Template.APPROVE] = Template.APPROVE
    title: PlainText
    # Twelve of the action, and eight of what changed when Jess asks again
    facts: Annotated[list[Fact], Field(max_length=20)] = []
    # The text a yes sends, whole and exact, which the card quotes: only ever text
    quoted: str | None = None
    warning: Markdown | None = None
    # Above everything else, in place of the title
    large_warning: LargeWarning | None = None
    # What ticking "Don't ask again" allows, in its exact words; None: it isn't offered
    tick: PlainText | None = None
    yes_label: PlainText
    no_label: PlainText

    @model_validator(mode="after")
    def _no_tick_beside_a_warning(self) -> Self:
        if self.tick is not None and (self.warning is not None or self.large_warning is not None):
            msg = "A card with a warning offers no tick"
            raise ValueError(msg)
        return self


# What a question card may carry: an approval's payload is never given, it is built from the action
type QuestionPayload = Annotated[ChoosePayload | ConfirmPayload | FillInPayload, Field(discriminator="template")]
type Payload = Annotated[
    ChoosePayload | ApprovePayload | ConfirmPayload | FillInPayload, Field(discriminator="template")
]


class ChooseAnswer(_Data):
    template: Literal[Template.CHOOSE] = Template.CHOOSE
    option: OptionKey
    # With the suggested option, on a card that offers it (`tick`)
    dont_ask_again: bool | None = None


class ApproveAnswer(_Data):
    template: Literal[Template.APPROVE] = Template.APPROVE
    approved: bool
    # With a yes, on a card that offers it (`tick`)
    dont_ask_again: bool | None = None
    # With a yes, on a card that offers it (`usual_label`): to the address you know instead
    to_usual: bool | None = None
    # With a no: what to do instead. It is then a new instruction, not a final no (D16)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None


class ConfirmAnswer(_Data):
    template: Literal[Template.CONFIRM] = Template.CONFIRM
    confirmed: bool
    # With a yes, on a card that lists several things (`captures.proposals`): those it leaves out
    left_out: Annotated[tuple[UUID, ...], Field(max_length=100)] | None = None


class FillInAnswer(_Data):
    """The value, as text: a number in decimal digits, a date as YYYY-MM-DD."""

    template: Literal[Template.FILL_IN] = Template.FILL_IN
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

    def number(self) -> Decimal:
        return Decimal(self.value)

    def date(self) -> date:
        return date.fromisoformat(self.value)


type Answer = Annotated[ChooseAnswer | ApproveAnswer | ConfirmAnswer | FillInAnswer, Field(discriminator="template")]
PAYLOAD: TypeAdapter[ChoosePayload | ApprovePayload | ConfirmPayload | FillInPayload] = TypeAdapter(Payload)
ANSWER: TypeAdapter[ChooseAnswer | ApproveAnswer | ConfirmAnswer | FillInAnswer] = TypeAdapter(Answer)


def answer_error(
    payload: ChoosePayload | ApprovePayload | ConfirmPayload | FillInPayload, answer: object
) -> str | None:
    """Why the answer doesn't fit the card, or None when it does."""
    if getattr(answer, "template", None) != payload.template:
        return f"This card takes a {payload.template.value} answer"
    if isinstance(payload, ChoosePayload) and isinstance(answer, ChooseAnswer):
        return _choice_error(payload, answer)
    if isinstance(payload, ApprovePayload) and isinstance(answer, ApproveAnswer):
        return _approval_error(payload, answer)
    if isinstance(payload, FillInPayload) and isinstance(answer, FillInAnswer):
        return _value_error(payload.field, answer)
    return None


def _choice_error(payload: ChoosePayload, answer: ChooseAnswer) -> str | None:
    if answer.option not in {option.key for option in payload.options}:
        return "No such option on this card"
    ticks = payload.tick is not None and answer.option == payload.suggested
    return "This card has nothing to stop asking about" if answer.dont_ask_again and not ticks else None


def _approval_error(payload: ApprovePayload, answer: ApproveAnswer) -> str | None:
    if answer.dont_ask_again and (payload.tick is None or not answer.approved):
        return "This card has nothing to stop asking about"
    if answer.to_usual and (
        not answer.approved or payload.large_warning is None or not payload.large_warning.usual_label
    ):
        return "This card has no usual address to send to"
    return "A reason goes with a no" if answer.reason is not None and answer.approved else None


def _value_error(field: FillInField, answer: FillInAnswer) -> str | None:
    try:
        if field.kind == "number" and not answer.number().is_finite():
            return "A number is needed"
        if field.kind == "date":
            answer.date()
    except InvalidOperation, ValueError:
        return "A number is needed" if field.kind == "number" else "A date is needed, as YYYY-MM-DD"
    return None


def expiry_answer(template: Template) -> ApproveAnswer | ConfirmAnswer | None:
    """What an expired card counts as: no, for a yes or no question; nothing for the others."""
    if template is Template.APPROVE:
        return ApproveAnswer(approved=False)
    if template is Template.CONFIRM:
        return ConfirmAnswer(confirmed=False)
    return None
