"""
Browsing from home (tech §5.5, §1.18): its two containers are closed around the way into your tailnet, and nothing there is reached.

Tailscale's own access rule keeps pages out of your tailnet, so it is tried, from the `api` container. The computer being
off is never a failure: pages go out directly then.
"""

from jess_host.doctor.checks.closed import holds, of_service, service_of
from jess_host.doctor.checks.egress import is_shipped, kinds_reached, open_in, others_on, shared
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Container, Context, FactUnavailableError
from jess_host.install.layout import HOME_EXIT
from jess_host.install.stack import has_home_route

_PROXY_ON = ("sandbox", "egress-secrets", "home-exit")
# Who may be on each network, and whether it is closed to the internet
_INSIDE = {"home-exit": ({"egress-home", "home-exit"}, True)}
_OUTSIDE = {"home-exit-internet": ({"home-exit"}, False)}
_START = "home-exit/start.sh"
# In memory: where `secrets` leaves the key that joins your tailnet
_DESK, _AT_THE_DESK = "home-exit-desk", {"home-exit", "secrets"}
_AS_SHIPPED = (
    "Turn off Browse from home in Settings, Tools and models. Then put config/compose.yaml, config/egress/ and "
    "config/home-exit/ back as the release has them (run the installer again), and turn it on again."
)
_NARROW = (
    "In Tailscale, narrow the access rule as step 2 of Browse from home says, in Settings, Tools and models, then run "
    "the test there again. Until it passes, turn it off."
)


@check("home-route", group="security")
def home_route(context: Context) -> list[Result]:
    proxies, exits = of_service(context, "egress-home"), of_service(context, "home-exit")
    if not proxies and not exits and not has_home_route(context.env_file()):
        return [Result("home-route", Status.PASS, "Browsing from home isn't set up.")]
    wrong = [
        *(problem for proxy in proxies for problem in _proxy(context, proxy)),
        *(problem for each in exits for problem in _exit(context, each)),
        *_around(context, inside=bool(proxies or exits), outside=bool(exits)),
    ]
    if wrong:
        message = f"Browsing from home isn't closed: {'; '.join(wrong)}."
        return [Result("home-route", Status.FAILURE, message, _AS_SHIPPED)]
    if not proxies or not exits:
        message = "Browsing from home is on, but its containers aren't all there. Pages go out directly meanwhile."
        return [Result("home-route", Status.WARNING, message, "Start them with `docker compose up --detach`.")]
    message = "The way out through your home computer is reached by its own proxy alone, and holds nothing of yours."
    return [Result("home-route", Status.PASS, message), _rules(context)]


def _proxy(context: Context, proxy: Container) -> list[str]:
    kinds = kinds_reached(context, proxy)
    unlisted = (
        [f"{proxy.name}'s settings don't refuse every address of these kinds: {', '.join(kinds)}"] if kinds else []
    )
    return [*open_in(context, proxy, _PROXY_ON), *unlisted]


def _exit(context: Context, container: Container) -> list[str]:
    allowed = {context.root / HOME_EXIT, *(path for path in container.mounts if is_shipped(path, (_START,)))}
    networks = {f"{context.project}_{name}" for name in (*_INSIDE, *_OUTSIDE)}
    wrong = holds(container, allowed, allowed - {context.root / HOME_EXIT})
    wrong += [f"it mounts the volume {name}" for name in container.volumes if name != f"{context.project}_{_DESK}"]
    wrong += [f"it publishes port {port.host_port}" for port in container.ports]
    wrong += [f"it is on the network {name}" for name in container.networks if name not in networks]
    wrong += [f"it isn't on the network {name}" for name in sorted(networks) if name not in container.networks]
    # Tailscale's own name for its key, which holds none of the usual words
    wrong += [f"{name} in its environment" for name in container.environment if name.startswith("TS_AUTH")]
    return [f"{container.name}: {problem}" for problem in wrong]


def _around(context: Context, *, inside: bool, outside: bool) -> list[str]:
    """Who else is near them. Docker makes a network with the first container on it."""
    containers = context.jess_containers()
    networks = (_INSIDE if inside else {}) | (_OUTSIDE if outside else {})
    return [
        *others_on(context, networks),
        *shared(context, containers, {HOME_EXIT: {"home-exit"}}),
        *(
            f"{each.name} mounts the volume {_DESK}"
            for each in containers
            if f"{context.project}_{_DESK}" in each.volumes and service_of(context, each) not in _AT_THE_DESK
        ),
    ]


def _rules(context: Context) -> Result:
    try:
        rules = context.host.home_rules(context.container_of("api"))
    except FactUnavailableError as error:
        message = f"Could not check what is reached through your home computer: {error}"
        return Result("home-route:rules", Status.FAILURE, message, "Fix what stopped the check, then run it again.")
    if broken := [name for name, held in rules.items() if not held]:
        message = f"Through your home computer, these rules don't hold: {'; '.join(broken)}."
        return Result("home-route:rules", Status.FAILURE, message, _NARROW)
    if not rules:
        return Result(
            "home-route:rules", Status.PASS, "No page goes through your home computer now, so its rules weren't tried."
        )
    message = f"Through your home computer, nothing of your tailnet is reached: {len(rules)} rules tried."
    return Result("home-route:rules", Status.PASS, message)
