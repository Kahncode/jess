"""
Doing something on a website (tech §5.5): the tool that asks you, and the browser of the run that your yes starts.

A page's words choose nothing here. What is typed is one of the values you approved, by its name; what is picked is an
option the page shows; and no address is ever given but the one on the card.
"""

from collections.abc import Mapping
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.browser.interface import Control, Page
from jess.commands.decisions.templates import PlainText
from jess.commands.effects.requesting import RequestEffect
from jess.commands.importing.keeping import first_space
from jess.commands.layer import CommandError
from jess.commands.runs.on_a_website import OnAWebsite
from jess.commands.websites.action import DoOnWebsite, Filled, Given
from jess.commands.workspaces.folder import digest
from jess.outside.sources import Whose, declare
from jess.tools.effects import EffectResult, run_effect
from jess.tools.registry import NOT_SUB_RUNS, ON_WEBSITES, Call, Result, tool
from jess.tools.sandboxed import opened
from jess.tools.services import space_of_run
from jess.web.addresses import checked

_SAID = 100
_TICKS = frozenset({"checkbox", "radio"})
_ON_OFF = ("on", "off")

declare(Page, Whose.WEB, "address")
declare(Control, Whose.PART, "kind")


class OnWebsite(BaseModel):
    """`address`: the page to start from. `values`: all that the site may be given, each by what its field is."""

    model_config = ConfigDict(extra="forbid")
    address: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]
    what: PlainText = Field(description="The exact thing to do there, as the user reads it on the card")
    values: Annotated[list[Filled], Field(max_length=30)] = []
    files: Annotated[list[str], Field(max_length=10, description="Names of files of this task to give it")] = []
    also: Annotated[
        list[str], Field(max_length=5, description="Other sites it must send to, when a try said so: shop.example.com")
    ] = []


class SameNameError(CommandError):
    code = "same_name"

    def __init__(self) -> None:
        super().__init__("Each value and each file needs a name of its own")


class NoSuchFileError(CommandError):
    code = "no_such_file"

    def __init__(self) -> None:
        super().__init__("This isn't a file of the task: files_list says which there are")


@tool(
    "website_do",
    "Do one thing on a website for the user, such as sending a form or booking, in a browser. It always asks the user"
    " first, with a card that shows the site, the thing and every value. Whoever does it knows nothing but what you give"
    " here: give each value the form will ask for, whole. It can't sign in, pay or pass a check for humans. To read a"
    " page, use web_research.",
    OnWebsite,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=(RequestEffect,),
)
async def website_do(call: Call, wanted: OnWebsite) -> Result:
    start, also = checked(wanted.address), [checked(f"https://{each}/").host for each in wanted.also]
    names = [each.name for each in wanted.values]
    last_names = [each.rpartition("/")[2] for each in wanted.files]
    if len({*names}) < len(names) or len({*last_names}) < len(last_names):
        raise SameNameError
    files = await _given(call, wanted.files) if wanted.files else ()
    async with call.transaction() as session:
        space_id = await space_of_run(session, call.held.id) or await first_space(session)
    return await run_effect(
        call,
        DoOnWebsite(
            space_id=space_id,
            address=start.address,
            site=start.host,
            what=wanted.what,
            values=tuple(wanted.values),
            files=files,
            also=tuple(dict.fromkeys(also)),
        ),
    )


async def _given(call: Call, names: list[str]) -> tuple[Given, ...]:
    there = (await opened(call, to_read=True)).held.files
    # Your yes starts another run, which finds the files of a task or a chat alone
    if (call.held.item_id is None and call.held.about_chat_id is None) or not there.keys() >= {*names}:
        raise NoSuchFileError
    return tuple(Given(name=each, digest=digest(there[each])) for each in names)


class Step(BaseModel):
    """
    One step, and the page after it.

    `open` and `read` need nothing more. `click`: a `control`. `type`: a `control` and the name of a value. `choose`: a `control` and one of its options. `attach`: a `control` and the name of a file.
    """

    model_config = ConfigDict(extra="forbid")
    do: Literal["open", "read", "click", "type", "choose", "attach"]
    control: Annotated[int, Field(ge=1, le=1_000)] | None = None
    value: str | None = Field(
        default=None, max_length=200, description="The name of a value you were given, never text"
    )
    option: str | None = Field(default=None, max_length=1_000)
    file: str | None = Field(default=None, max_length=500)


class NoWebsiteError(CommandError):
    code = "no_website"

    def __init__(self) -> None:
        super().__init__("Only what the user approved on a website has a browser")


class NotApprovedError(CommandError):
    """It names nothing you approved, or nothing the page shows."""

    code = "not_approved"


@tool("browser", "The browser, one step at a time.", Step, answers=Page, given_to=ON_WEBSITES)
async def browser(call: Call, step: Step) -> Result:
    if (site := call.held.website) is None:
        raise NoWebsiteError
    page = await _done(site, step)
    site.page = page
    site.refused.update(page.refused)
    return Result(f"{_did(step)}: {page.address[:_SAID]}", page, output=_refused(page))


async def _done(site: OnAWebsite, step: Step) -> Page:
    if step.do == "open":
        return await site.browser.open(site.address)
    if step.do == "read":
        return await site.browser.read()
    control = _control(site, step)
    if step.do == "type":
        text = _named(site.values, step.value, "a value")
        site.begin()
        return await site.browser.type(control.control, text)
    if step.do == "attach":
        file = _named({each: each for each in site.files}, step.file, "a file")
        site.begin()
        return await site.browser.attach(control.control, [file])
    if step.do == "choose":
        option = _named({each: each for each in _options(control)}, step.option, "an option of this control")
        site.begin()
        return await site.browser.choose(control.control, option)
    site.begin()
    site.before, site.clicked = site.page.text if site.page else "", True
    return await site.browser.click(control.control)


def _control(site: OnAWebsite, step: Step) -> Control:
    there = {each.control: each for each in site.page.controls} if site.page else {}
    if step.control is None or (found := there.get(step.control)) is None:
        msg = "The page has no such control now. Read it again"
        raise NotApprovedError(msg)
    return found


def _options(control: Control) -> list[str]:
    return [*_ON_OFF] if control.kind in _TICKS else control.options


def _named(known: Mapping[str, str], name: str | None, what: str) -> str:
    if name is None or name not in known:
        msg = f"This isn't {what} you have: name one exactly, and never write anything else"
        raise NotApprovedError(msg)
    return known[name]


def _did(step: Step) -> str:
    return {"open": "Opened", "read": "Read", "click": "Clicked", "type": "Filled in"}.get(step.do, "Chose")


def _refused(page: Page) -> str | None:
    """For Show work: what the pages asked for and didn't get."""
    return f"Refused: {', '.join(page.refused)}" if page.refused else None
