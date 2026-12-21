"""The Updates page (setup-updates.js): the version that runs, the mode, the version waiting, and the history."""

from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.settings import UpdateMode, read_settings
from jess.commands.updates.offers import UpdateAnswer
from jess.commands.updates.results import HistoryEntry
from jess.db.update_models import UpdateOffer, UpdateResult

HISTORY_KEPT = 50


class WaitingVersion(BaseModel):
    """A newer version offered and not skipped: waiting for your answer, or to install in the next window."""

    version: str
    answer: UpdateAnswer | None
    notes: str


class UpdatesView(BaseModel):
    version: str
    # When this version was installed by the updater; None when it was installed otherwise
    installed_at: datetime | None
    mode: UpdateMode
    waiting: WaitingVersion | None
    history: list[HistoryEntry]


def _key(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(part) for part in version.split("+", maxsplit=1)[0].split("-", maxsplit=1)[0].split("."))
    except ValueError:
        return ()


def _waiting(offers: list[UpdateOffer], running: str) -> WaitingVersion | None:
    newer = [offer for offer in offers if _key(offer.version) > _key(running)]
    if not newer:
        return None
    # The newest version, and of its images the last offered
    newest = max(newer, key=lambda offer: (_key(offer.version), offer.created_at))
    if newest.answer == UpdateAnswer.SKIP:
        return None
    answer = UpdateAnswer(newest.answer) if newest.answer else None
    return WaitingVersion(version=newest.version, answer=answer, notes=newest.notes)


def _skipped(offers: list[UpdateOffer]) -> list[HistoryEntry]:
    entries: dict[str, HistoryEntry] = {}
    for offer in sorted(offers, key=lambda offer: offer.created_at):
        if offer.answer == UpdateAnswer.SKIP:
            entries[offer.version] = HistoryEntry(
                version=offer.version, at=offer.created_at, outcome="skipped", from_version=None, notes=offer.notes
            )
    return list(entries.values())


async def read_updates(session: AsyncSession, running: str) -> UpdatesView:
    """`running`: the version of this process, the one installed."""
    offers = list((await session.execute(select(UpdateOffer))).scalars())
    statement = select(UpdateResult).order_by(UpdateResult.happened_at.desc()).limit(HISTORY_KEPT)
    results = list((await session.execute(statement)).scalars())
    history = [
        HistoryEntry(
            version=result.version,
            at=result.happened_at,
            outcome=result.outcome,  # pyright: ignore[reportArgumentType] - the table's check keeps it to these
            from_version=result.from_version,
            notes=result.notes,
        )
        for result in results
    ]
    history = sorted([*history, *_skipped(offers)], key=lambda entry: entry.at, reverse=True)[:HISTORY_KEPT]
    installed = next((r.happened_at for r in results if r.outcome == "updated" and r.version == running), None)
    return UpdatesView(
        version=running,
        installed_at=installed,
        mode=(await read_settings(session)).update_mode,
        waiting=_waiting(offers, running),
        history=history,
    )
