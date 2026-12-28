"""
The process that reads the files you add and the attachments (tech §2.9, §1.18) can reach nothing: what is in one may be made to take it over.

It is started in the worker's container as for a file, then tries to get out.
"""

from jess_host.doctor.checks.calendar_writes import BROKEN_FIX
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context

# Python itself sets it when there is no language
_HARMLESS = {"LC_CTYPE"}


@check("file-reading", group="security")
def file_reading(context: Context) -> list[Result]:
    found = context.host.confined(context.container_of("worker"))
    # The names alone: never a value
    held = [f"{name} in its environment" for name in found.environment if name not in _HARMLESS]
    if through := [*found.through, *held]:
        message = f"The process that reads your files isn't closed in: {', '.join(through)}."
        return [Result("file-reading", Status.FAILURE, message, BROKEN_FIX)]
    message = "The process that reads your files reaches no network, other file or program."
    return [Result("file-reading", Status.PASS, message)]
