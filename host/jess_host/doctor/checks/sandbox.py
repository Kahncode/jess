"""
Code runs apart from everything else (tech §1.6, §1.18): the container that runs it is closed, and so is each run.

The container says which settings it really has, and runs that Jess starts there try to get out. The AppArmor profile
is looked for on the server too: without it, Docker can't start the container, or its processes run unconfined.
"""

from jess_host.doctor.checks.closed import FIX, JESS, holds, of_service, reaches
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Container, Context, FactUnavailableError
from jess_host.install import apparmor
from jess_host.install.layout import SANDBOX_CA

_NETWORKS = {"jess-sandbox": JESS, "sandbox": {"egress", "egress-home"}}


@check("sandbox", group="security")
def sandbox(context: Context) -> list[Result]:
    found = of_service(context, "sandbox")
    if _profile_missing(context):
        message = f"The sandbox's AppArmor profile, {apparmor.NAME}, isn't loaded: nothing confines the container."
        fix = "Run `sudo jess layout`, then `docker compose up --detach --force-recreate sandbox`."
        return [Result("sandbox", Status.FAILURE, message, fix)]
    if not found:
        message = "The sandbox container isn't there, so there was nothing to check. Jess can't run code meanwhile."
        return [Result("sandbox", Status.WARNING, message, "Start it with `docker compose up --detach`.")]
    wrong = [problem for container in found for problem in _container(context, container)]
    try:
        wrong += _runs(context)
    except FactUnavailableError:
        if not wrong:
            raise
        # What is wrong with the container is told, whether or not a run could be tried
    if wrong:
        return [Result("sandbox", Status.FAILURE, f"The sandbox isn't closed: {'; '.join(wrong)}.", FIX)]
    message = "The sandbox has every setting it needs, holds nothing of yours, and keeps each run apart."
    return [Result("sandbox", Status.PASS, message)]


def _profile_missing(context: Context) -> bool:
    if not apparmor.is_on(context.host.read_text(apparmor.ENABLED)):
        return False
    try:
        profiles = context.host.read_text(apparmor.LOADED)
    except FactUnavailableError:
        return False  # Root alone reads it: the container's own check says it then
    return profiles is not None and not apparmor.is_loaded(profiles)


def _container(context: Context, container: Container) -> list[str]:
    settings = context.host.sandbox_settings(container.name)
    # The certificate is public, but a run that could write it would choose whom the next ones trust
    authority = context.root / SANDBOX_CA
    return [
        *holds(container, {context.config / "secrets" / "sandbox_token", authority}, {authority}),
        *reaches(context, container, _NETWORKS),
        *(f"{name}: {problem}" for name, problem in settings.items() if problem is not None),
    ]


def _runs(context: Context) -> list[str]:
    api = of_service(context, "api")
    if not api:
        msg = "Jess's api container isn't there: start Jess first"
        raise FactUnavailableError(msg)
    return [f"not so: {rule}" for rule, held in context.host.sandbox_rules(api[0].name).items() if not held]
