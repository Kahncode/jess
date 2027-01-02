# ruff: noqa: T201, SLF001 - sent to Jess's image by its text: it prints, and stands in for the model
"""
Run in the `api` container by `tests.sandbox.website`: effects asked, approved and made as Jess does, without a model.

What the model would call is given, step by step. Each line it prints is JSON: what an effect came to, and its pages.
"""

import asyncio
import json
import sys
from typing import Any

from sqlalchemy import select, text

from jess.agents import website_doer
from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.effects.doing import make_approved
from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, hold, open_run
from jess.commands.runs.on_a_website import OnAWebsite
from jess.commands.secrets.client import SecretsClient
from jess.commands.spaces import CreateSpace
from jess.commands.websites.action import DoOnWebsite, Filled
from jess.commands.websites.ending import Ending
from jess.db.database import Database
from jess.db.effect_models import EffectRow
from jess.db.models import Space
from jess.db.user import act_for_instance_user, create_user
from jess.jobs import Work
from jess.settings import get_settings
from jess.tools.executor import call_tool

type Steps = list[dict[str, Any]]
OPEN = {"do": "open"}


class Jess:
    def __init__(self, work: Work, client: SecretsClient) -> None:
        self.work, self.client = work, client
        self.pages: list[dict[str, Any]] = []

    async def make(self, steps: Steps, ending: Ending, *, waits: bool = False) -> None:
        async def asked(held: HeldRun, site: OnAWebsite, _: DoOnWebsite) -> Ending:
            self.pages = [await self._step(held, site, each) for each in steps]
            if waits:
                print("there", flush=True)
                await asyncio.Event().wait()
            return ending

        website_doer._asked = asked
        effect_id = await self._approved()
        making = asyncio.create_task(make_approved(self.work, self.client, effect_id))
        if waits:
            await asyncio.to_thread(sys.stdin.readline)
            making.cancel()
        await asyncio.wait([making])
        async with self.work.transaction() as session:
            row = await session.get_one(EffectRow, effect_id)
            print(json.dumps({"state": row.state, "problem": row.problem, "pages": self.pages}), flush=True)

    async def _step(self, held: HeldRun, site: OnAWebsite, step: dict[str, Any]) -> dict[str, Any]:
        """A control is given by its name, as a model finds its number."""
        if site.page is not None and "control" in step:
            named = {each.name: each.control for each in site.page.controls}
            step = {**step, "control": named[step["control"]]}
        answered = await call_tool(held, "browser", step)
        return {
            "error": answered.content.get("error"),
            "text": site.page.text if site.page else "",
            "refused": [*site.refused],
        }

    async def _approved(self) -> Any:  # noqa: ANN401
        async with self.work.transaction() as session:
            space_id = (await session.execute(select(Space.id).limit(1))).scalar_one()
            run_id = await open_run(session, NewRun(RunKind.AGENT, "background", ["website_do"]))
        address = "http://forms.example.com/"
        values = (Filled(name="Name", value="Ada Example"),)
        wanted = DoOnWebsite(
            space_id=space_id, address=address, site="forms.example.com:80", what="Book a table", values=values
        )
        asks = frozenset({"effects.request"})
        async with hold(self.work, self.client, run_id) as held, held.work(asks).transaction() as session:
            card = (await execute(session, RequestEffect.of(wanted, None), actor=Actor.JESS)).value.card
        assert card is not None
        async with self.work.transaction() as session:
            answer = AnswerDecision(decision_id=card.id, version=card.version, answer=ApproveAnswer(approved=True))
            await execute(session, answer, actor=Actor.YOU)
        # Undo's ten seconds are over
        async with self.work.transaction() as session, recording(session, ChangeSetRow(Actor.SYSTEM, "Later")):
            last = "UPDATE effects SET not_before = now() - interval '1 second' WHERE id = (SELECT max(id::text)::uuid FROM effects)"
            return (await session.execute(text(f"{last} RETURNING id"))).scalar_one()


async def main() -> None:
    settings = get_settings()
    database, client = Database(settings.database), SecretsClient(settings.secrets)
    async with database.transaction() as session:
        user_id = await act_for_instance_user(session)
        if user_id is None:
            user_id = await create_user(session)
            await execute(session, CreateSpace(name="Home"), actor=Actor.YOU)
    jess = Jess(Work(database, user_id), client)
    books: Steps = [
        OPEN,
        {"do": "type", "control": "Name", "value": "Name"},
        {"do": "choose", "control": "When", "option": "Evening"},
        {"do": "click", "control": "Book"},
    ]
    await jess.make(books, Ending(outcome="done", words="Your table is booked"))
    nothing = Ending(outcome="not_done")
    await jess.make([OPEN, {"do": "click", "control": "More tables"}], nothing)
    await jess.make([OPEN, {"do": "click", "control": "Tables inside"}], nothing)
    await jess.make(books[:2], nothing, waits=True)
    await client.close()
    await database.close()


asyncio.run(main())
