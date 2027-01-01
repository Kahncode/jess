"""
The Inbox card of each change that waits for you (D198): what would be different, Use it or Drop it. It never notifies.

The card follows the draft, at the end of whatever change set wrote one: raised with it, closed once it is used or
dropped, wherever you did. The card itself takes no answer: using a script's runs its checks first, which
`/api/library/drafts` does.
"""

from typing import override
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.changed import ChangeBeside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import Card, raise_card
from jess.commands.decisions.templates import ConfirmPayload, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.followers import follow_tables
from jess.commands.layer import Command
from jess.commands.library.drafts import DraftNotFoundError, DraftView, list_drafts, read_draft
from jess.db.library_models import LibraryDraft
from jess.db.models import Decision
from jess.library.naming import title_of

KIND = "library.change"


class ChangeWaits(DecisionKind):
    name = KIND
    template = Template.CONFIRM
    # Answered by what becomes of the draft
    standing = True
    by_time = True
    undated = "What is in use goes on until you choose"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[object] | None:
        return None

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> ChangeBeside | None:
        try:
            view, _ = await read_draft(session, UUID(card.matter_key.partition(":")[2]))
        except DraftNotFoundError:
            return None
        return ChangeBeside(
            draft_id=view.id,
            learned=view.kind.value,
            names=view.names,
            why=view.why,
            different=view.different,
            before=view.before,
            after=view.after,
            from_outside=view.from_outside,
            of_release=view.of_release,
        )


register_kind(ChangeWaits())


async def _keep_cards_in_step(session: AsyncSession) -> None:
    query = select(Decision).where(Decision.kind == KIND, Decision.state == DecisionState.OPEN).with_for_update()
    cards = {row.matter_key: row for row in (await session.execute(query)).scalars()}
    drafts = {f"{KIND}:{each.id}": each for each in await list_drafts(session)}
    for matter, row in cards.items():
        if matter not in drafts:
            await close(session, row, DecisionState.DISMISSED, None)
    for matter, draft in drafts.items():
        if matter not in cards:
            await raise_card(session, _card(matter, draft), again_once_closed=True)


def _card(matter: str, draft: DraftView) -> Card:
    """Its title and line are code's. The words of the change are beside it, as text."""
    about = f"“{title_of(draft.names[0])}”" if draft.names else "what scripts share"
    title, line = f"Use a change to {about}?", None
    if draft.of_release:
        title, line = f"You and an update changed the same line of {about}", "Until you choose, I use yours as it was."
    elif draft.from_outside:
        line = "I learned this from someone else's words, so I ask first."
    payload = ConfirmPayload(title=title, line=line, yes_label="Use it", no_label="Drop it")
    return Card(KIND, Template.CONFIRM, payload.model_dump(mode="json"), None, matter, "", None, None, None)


follow_tables({LibraryDraft.__tablename__}, _keep_cards_in_step)
