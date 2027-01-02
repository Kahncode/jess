"""
Answering a comment on a file in Drive (features §15), as an effect.

It goes in its thread, where everyone who sees the file reads it. `secrets` refuses it once the thread has another answer than those you saw.
"""

from typing import Annotated

from pydantic import Field

from jess.commands.decisions.templates import Fact
from jess.commands.drive.filing import OfFile
from jess.commands.drive.opening import open_project_files
from jess.commands.effects.actions import Doing, EffectFailedError, TargetState, register_effect
from jess.commands.own_events.saying import named, plain
from jess.providers.problems import ProviderError
from jess.providers.project_files import FileComment
from shared.drive_contract import DriveAction, FileChange, FileId, digest_of_text

MOST_ANSWER = 4_000
_SHOWN = 200


@register_effect
class AnswerComment(OfFile):
    action = DriveAction.ANSWER.value
    does = "answer comments in Drive"
    happened, did_not = "It is there", "It isn't"
    yes_label, no_label = "Answer", "Don't"
    comment_id: FileId
    text: Annotated[str, Field(min_length=1, max_length=MOST_ANSWER)]

    def change(self) -> FileChange:
        words = digest_of_text(self.text)
        return FileChange(action=DriveAction.ANSWER, file=self.file_id, comment=self.comment_id, text=words)

    def text_written(self) -> str | None:
        return self.text

    def title(self) -> str:
        return f"Answer a comment on {named(self.name)}"

    async def read_target(self, doing: Doing) -> TargetState | None:
        """The thread as it is now, and who sees the file."""
        file = await self._file(doing, self.file_id)
        try:
            async with doing.work.outside_run().transaction() as session:
                files = await open_project_files(session, doing.client, self.connection_id)
            threads = await files.comments(self.file_id) or ()
        except ProviderError:
            words = "Drive isn't answering now"
            raise EffectFailedError(words) from None
        thread = next((each for each in threads if each.external_id == self.comment_id), None)
        if thread is None:
            words = "The comment isn't there any more"
            raise EffectFailedError(words)
        return TargetState(version=thread.version, facts={"Comment": _said(thread)}, others_see=file.shared)

    def facts(self, target: TargetState | None) -> list[Fact]:
        comment = target.facts.get("Comment") if target else None
        return [*([Fact(label="Comment", value=comment)] if comment else []), *super().facts(target)]


def _said(thread: FileComment) -> str:
    """Its last words, which are what is answered."""
    by, text = (thread.answers[-1].by, thread.answers[-1].text) if thread.answers else (thread.by, thread.text)
    said = f"{plain(by) or 'Someone'}: {plain(text)}"
    return said if len(said) <= _SHOWN else f"{said[: _SHOWN - 1].rstrip()}…"
