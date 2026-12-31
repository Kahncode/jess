"""What stopped a run of an import, as its rows keep it: a code, words for you, and whether trying again may help."""

from uuid import UUID

from jess.commands.layer import CommandError
from jess.commands.sources.queueing import Failure
from shared.core.logging import get_logger

# The dump isn't there any more: adding it again is another import
_GONE = frozenset({"file_missing", "dump_deleted"})


def failed_with(error: Exception, run_id: UUID) -> Failure:
    if isinstance(error, CommandError):
        return Failure(error.code, str(error), again=error.code not in _GONE)
    get_logger().error("An import could not be gone through", run=str(run_id), exc_info=error)
    return Failure("unexpected", "Something went wrong on my side")
