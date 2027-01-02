"""
The monthly look at models (tech §4.3, D160): a script, which changes nothing and tests nothing.

It reads the places' lists, compares your picks that are paid by use with what is on offer (`comparing`), by what each
read and wrote last month, and raises one card at most, for the change worth most (`suggesting`). Models that
transcribe, find by meaning or read aloud have no public score, so they are compared only once yours ends
(`tell_endings`, after each daily read).
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.limits import month_start, next_month
from jess.commands.decisions.better_model import ModelBeside, ModelSide
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.models.comparing import TYPICAL, Tokens, best_change, costs_less, in_place_of, is_better
from jess.commands.models.picks import Pick, chosen_models
from jess.commands.models.places import NEEDS_PLACE, paid_by_use
from jess.commands.models.prices import MILLION, pick_of, read_prices
from jess.commands.models.roles import OF_ANOTHER_KIND, Role, follows
from jess.commands.models.speech import SECONDS_AN_HOUR
from jess.commands.models.suggesting import CloseSuggestions, declined, suggest_better, suggest_instead
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.secrets.client import SecretsClient
from jess.commands.zones import zone_or_utc
from jess.db.model_models import CostEntry, EmbeddingModel, ModelPrice, SpeechModel
from jess.settings import get_settings
from shared.models_contract import Place

# Noon in UTC: the first of the month is then in the same month in every time zone, whose last month is counted
_LOOKS_AT = time(12)
_NOTHING = Tokens(0, 0)


@dataclass(frozen=True)
class _Pick:
    """A model of yours that writes text, and what it did last month in the roles it was picked for."""

    slot: str
    yours: ModelPrice
    used: Tokens
    # It is given pictures
    sees: bool
    # All of its list: none of these is worth a card
    beside: Collection[Pick]


@dataclass(frozen=True)
class _Known:
    chosen: Mapping[str, list[Pick]]
    listed: Mapping[Pick, ModelPrice]
    used: Mapping[tuple[Pick, str], Tokens]

    def picks(self) -> list[_Pick]:
        """Those paid by use. One no longer in its place's list is left out: Settings says it is gone."""
        found = []
        for slot, models in sorted(self.chosen.items()):
            if slot in OF_ANOTHER_KIND:
                continue
            roles = [role for role in Role if role.value == slot or self._follows(role, slot)]
            for model in models:
                if paid_by_use(model.place) and (yours := self.listed.get(model)) is not None:
                    used = self._used(model, roles)
                    found.append(_Pick(slot, yours, used, sees=slot == Role.VISION, beside=models))
        return found

    def _follows(self, role: Role, slot: str) -> bool:
        return follows(role) == slot and role.value not in self.chosen

    def _used(self, model: Pick, roles: Iterable[Role]) -> Tokens:
        each = [self.used.get((model, role.value), _NOTHING) for role in roles]
        return Tokens(sum(it.read for it in each), sum(it.written for it in each), sum(it.calls for it in each))


async def _used_last_month(session: AsyncSession, at: datetime | None) -> dict[tuple[Pick, str], Tokens]:
    """What the ledger has of last month, at home, by model and role."""
    until = await month_start(session, at)
    since = await month_start(session, until - timedelta(days=1))
    entry = CostEntry
    query = (
        select(
            entry.place,
            entry.model,
            entry.role,
            func.sum(entry.read_tokens),
            func.sum(entry.written_tokens),
            func.count(),
        )
        .where(entry.created_at >= since, entry.created_at < until)
        .where(entry.read_tokens.is_not(None), entry.written_tokens.is_not(None))
        .group_by(entry.place, entry.model, entry.role)
    )
    rows = await session.execute(query)
    return {
        (Pick(place=Place(place), model=model), role): Tokens(int(read or 0), int(written or 0), calls)
        for place, model, role, read, written, calls in rows
    }


async def _read(session: AsyncSession, at: datetime | None = None) -> _Known:
    rows = (await session.execute(select(ModelPrice).execution_options(populate_existing=True))).scalars()
    listed = {pick_of(row): row for row in rows}
    return _Known(await chosen_models(session), listed, await _used_last_month(session, at))


def _side(row: ModelPrice, used: Tokens) -> ModelSide:
    return ModelSide(
        place=Place(row.place),
        model=row.model,
        name=row.name,
        score=None if row.score is None else float(row.score),
        read_per_million=float(row.read_price * MILLION),
        written_per_million=float(row.written_price * MILLION),
        last_month=float(used.cost(row)) if used.calls else None,
    )


def _beside(pick: _Pick, other: ModelPrice) -> ModelBeside:
    return ModelBeside(
        slot=pick.slot,
        yours=_side(pick.yours, pick.used),
        other=_side(other, pick.used),
        better=is_better(pick.yours, other),
        costs_less=costs_less(pick.yours, other, pick.used if pick.used.calls else TYPICAL),
        ends_on=pick.yours.ends_on,
    )


def _same_as(said_no_to: ModelSide | None, row: ModelPrice) -> bool:
    """Its price and its score are still those you said no to."""
    now = _side(row, _NOTHING)
    parts = ("score", "read_per_million", "written_per_million")
    return said_no_to is not None and all(getattr(said_no_to, part) == getattr(now, part) for part in parts)


async def _offered(session: AsyncSession, known: _Known) -> list[ModelPrice]:
    """The listed models, but those you said no to that are still the same."""
    no = await declined(session)
    return [row for pick, row in known.listed.items() if paid_by_use(pick.place) and not _same_as(no.get(pick), row)]


def _others(offered: Sequence[ModelPrice], pick: _Pick) -> list[ModelPrice]:
    return [row for row in offered if pick_of(row) not in pick.beside]


async def look(session: AsyncSession, at: datetime | None = None) -> bool:
    """
    Raise the card of the month of `at`, this one by default, for the change worth most. Whether there was one.

    A model you didn't use last month has nothing to gain.
    """
    known = await _read(session, at)
    offered = await _offered(session, known)
    # One that ends has a card of its own
    picks = [pick for pick in known.picks() if pick.used.calls and pick.yours.ends_on is None]
    changes = [
        (change.worth, pick.slot, _beside(pick, change.other))
        for pick in picks
        if (change := best_change(pick.yours, _others(offered, pick), pick.used, sees=pick.sees)) is not None
    ]
    if not changes:
        return False
    _, _, about = max(changes, key=lambda each: each[:2])
    since = await month_start(session, at)
    return await suggest_better(session, about, f"{since:%Y-%m}", next_month(since))


async def tell_endings(session: AsyncSession) -> None:
    """A card for each model of yours the list gives an end date, once for each date; those that no longer hold close."""
    await execute(session, CloseSuggestions(), actor=Actor.JESS)
    known, zone = await _read(session), await zone_or_utc(session)
    offered = await _offered(session, known)
    ending = [_instead(offered, pick) for pick in known.picks() if pick.yours.ends_on is not None]
    for slot in (Role.SPEECH_TO_TEXT.value, Role.EMBEDDINGS.value):
        ending += [await _cheapest_instead(session, slot, pick.model) for pick in known.chosen.get(slot, [])]
    for about in ending:
        if about is not None:
            await suggest_instead(session, about, zone)


def _instead(offered: Sequence[ModelPrice], pick: _Pick) -> ModelBeside | None:
    used = pick.used if pick.used.calls else TYPICAL
    other = in_place_of(pick.yours, _others(offered, pick), used, sees=pick.sees)
    return None if other is None else _beside(pick, other)


async def _cheapest_instead(session: AsyncSession, slot: str, model: str) -> ModelBeside | None:
    """Of those that transcribe or find by meaning, which are all kept with zero data retention, when yours ends."""

    def side(row: SpeechModel | EmbeddingModel) -> ModelSide:
        if isinstance(row, SpeechModel):
            return ModelSide(
                place=Place.OPENROUTER,
                model=row.model,
                name=row.name,
                per_hour=float(row.second_price * SECONDS_AN_HOUR),
            )
        return ModelSide(
            place=Place.OPENROUTER, model=row.model, name=row.name, read_per_million=float(row.read_price * MILLION)
        )

    def price(row: SpeechModel | EmbeddingModel) -> Decimal:
        return row.second_price if isinstance(row, SpeechModel) else row.read_price

    table = SpeechModel if slot == Role.SPEECH_TO_TEXT else EmbeddingModel
    rows = sorted((await session.execute(select(table))).scalars(), key=lambda row: (price(row), row.model))
    yours = next((row for row in rows if row.model == model and row.ends_on is not None), None)
    other = next((row for row in rows if row.ends_on is None and price(row) > 0), None)
    if yours is None or other is None:
        return None
    less = price(other) < price(yours)
    return ModelBeside(
        slot=slot, yours=side(yours), other=side(other), better=False, costs_less=less, ends_on=yours.ends_on
    )


async def _script(session: AsyncSession) -> Outcome:
    client = SecretsClient(get_settings().secrets)
    try:
        await read_prices(session, client)
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    finally:
        await client.close()
    if await look(session):
        return Outcome(result=RunResult.DELIVER, output="Found a model worth changing to")
    return Outcome(result=RunResult.SILENT, output="Your models are still the right ones")


def _next_look(after: datetime) -> datetime:
    """The first of the month."""
    first = datetime.combine(after.date().replace(day=1), _LOOKS_AT, after.tzinfo)
    return first if first > after else next_month(first)


ROUTINE = register_routine(
    Routine(
        name="models.look",
        label="the monthly look at models",
        script=_script,
        next_time=_next_look,
        needs=(NEEDS_PLACE,),
    )
)
