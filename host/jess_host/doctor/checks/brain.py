"""
The brain's search reaches Jess and nothing else, holds no key, and can't change a page (tech §1.2, §1.18, §6.2).

GBrain is a large program of someone else's that reads every page: what it could do with them is closed around it.
"""

from jess_host.doctor.checks.closed import FIX, JESS, holds, of_service, reaches
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context
from jess_host.install.layout import INDEX


@check("brain", group="security")
def brain(context: Context) -> list[Result]:
    found = of_service(context, "brain")
    if not found:
        message = "The brain container isn't there, so there was nothing to check. Search reads the files meanwhile."
        return [Result("brain", Status.WARNING, message, "Start it with `docker compose up --detach`.")]
    data = context.root / "data"
    mounts = {context.config / "secrets" / "brain_token", data, context.root / INDEX}
    wrong = [
        problem
        for container in found
        for problem in (*holds(container, mounts, {data}), *reaches(context, container, {"brain": JESS}))
    ]
    if wrong:
        return [Result("brain", Status.FAILURE, f"The brain container isn't closed in: {'; '.join(wrong)}.", FIX)]
    message = "The brain container reaches only Jess, holds no key but the token they share, and only reads data/."
    return [Result("brain", Status.PASS, message)]
