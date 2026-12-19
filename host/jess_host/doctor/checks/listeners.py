"""
Who listens beyond the server itself (tech §1.9, §1.18).

Jess publishes its ports on 127.0.0.1 only, and Tailscale proxies the app's: a Jess port on any other address is a
failure. Another program listening publicly, SSH included, is a warning: Jess shares the server and can't tell whether
a firewall closes that port.
"""

from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Context, Listener, PublishedPort, is_loopback, is_tailnet

_ALL_INTERFACES = {"", "0.0.0.0", "::"}  # noqa: S104 - the addresses this check looks for


@check("listeners", group="security")
def listeners(context: Context) -> list[Result]:
    containers = context.jess_containers()
    results: list[Result] = []
    jess_ports: set[int] = set()
    for container in containers:
        for port in container.ports:
            jess_ports.add(port.host_port)
            if not is_loopback(port.host_ip):
                results.append(_jess_port_result(container.name, port))
    seen: set[int] = set()
    for listener in context.host.listeners():
        if is_loopback(listener.address) or is_tailnet(listener.address) or listener.port in jess_ports:
            continue
        if listener.port not in seen:
            seen.add(listener.port)
            results.append(_other_listener_result(listener))
    if not results:
        results.append(Result("listeners", Status.PASS, "Only the server itself and the tailnet reach a listener."))
    return results


def _jess_port_result(container: str, port: PublishedPort) -> Result:
    where = "all interfaces" if port.host_ip in _ALL_INTERFACES else port.host_ip
    return Result(
        f"listeners:jess:{port.host_port}",
        Status.FAILURE,
        f"Jess publishes port {port.host_port} ({container}, {port.container_port}) on {where}, beyond this server.",
        f'Publish it on 127.0.0.1 only in config/compose.yaml ("127.0.0.1:{port.host_port}:'
        f'{port.container_port.split("/")[0]}"), then run `docker compose up --detach`.',
    )


def _other_listener_result(listener: Listener) -> Result:
    program = listener.program or "A program"
    where = "all interfaces" if listener.address in _ALL_INTERFACES else listener.address
    ssh = listener.port == 22 or listener.program == "sshd"  # noqa: PLR2004 - SSH's port
    fix = (
        "Once you can log in over Tailscale, close SSH to the internet (firewall, or ListenAddress in sshd_config)."
        if ssh
        else "If it doesn't need to be public, make it listen on 127.0.0.1 or the tailnet address, or close the port in the firewall."
    )
    return Result(
        f"listeners:other:{listener.port}",
        Status.WARNING,
        f"{program} listens on port {listener.port} on {where}, which may be reachable from the internet.",
        fix,
    )
