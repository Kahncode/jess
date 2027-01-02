"""
The sandbox's way out, against the real proxy (tech §1.4): each line of docs/research/sandbox-spikes.md, and the keys.

What the network alone enforces, no way round the proxy, is checked on the running stack by CI's `stack` job.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from shared.egress_contract import Reach, ReachResult
from shared.secrets_contract import Used
from tests.egress_bench import CREDENTIAL, NAMES, VALUE, Bench, egress_bench
from tests.fake_tailscale import SERVER, HomeExitContainer, home_exit

API, OTHER = "api.example.com", "other.example.org"
METADATA = "169.254.169.254"


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    yield from _bench(tmp_path)


@pytest.fixture
def asking_each_time(tmp_path: Path) -> Iterator[Bench]:
    """Its proxy uses an answer of `secrets` once. The shipped one, for a second (test_compose_egress)."""
    yield from _bench(tmp_path, answers_last="1ns")


def _bench(tmp_path: Path, answers_last: str | None = None) -> Iterator[Bench]:
    folder = tmp_path / "way out é"
    folder.mkdir()
    with egress_bench(folder, answers_last) as ready:
        yield ready
    # Whatever the test did, at the most talkative level
    assert not [line for line in ready.log if VALUE in line or CREDENTIAL in line]


def test_a_key_takes_its_placeholder_s_place_at_its_host_and_the_use_is_recorded(bench: Bench) -> None:
    host = bench.outside.at(API)
    key = bench.key(host)
    run = bench.run(host, keys=(key,))
    placeholder = run.placeholder(key)
    answers = [
        run.get(host, "/header", Authorization=f"Bearer {placeholder}"),
        run.get(host, f"/address?key={placeholder}"),
    ]
    assert [answer.status for answer in answers] == [200, 200]
    in_header, in_address = bench.outside.received
    assert in_header.headers["authorization"] == f"Bearer {VALUE}"
    assert in_address.path == f"/address?key={VALUE}"
    assert VALUE not in run.given.model_dump_json()

    reached = bench.reached(2)
    assert {(each.run, each.host, each.method, each.result, each.status) for each in reached} == {
        (run.lease.run, host, "GET", ReachResult.REACHED, 200)
    }
    uses = [event.happened for event in bench.vault.events(0) if isinstance(event.happened, Used)]
    assert uses == [Used(connection="example", run=run.lease.run, host=host)] * 2


def test_without_its_right_placeholder_nothing_goes_to_a_key_s_host(bench: Bench) -> None:
    host = bench.outside.at(API)
    key = bench.key(host)
    run, another = bench.run(host, keys=(key,)), bench.run(host, keys=(key,))
    unknown = "jess-placeholder-" + "A" * 43
    refused = [
        run.get(host),
        run.get(host, Authorization=f"Bearer {unknown}"),
        # Each run has its own
        run.get(host, Authorization=f"Bearer {another.placeholder(key)}"),
        # The key would travel in clear
        run.get_in_clear(host, Authorization=f"Bearer {run.placeholder(key)}"),
    ]
    # A tunnel asked for inside the tunnel is a request like another
    refused.append(run.get(host, method="CONNECT"))
    assert [answer.status for answer in refused] == [403] * 5
    assert bench.outside.received == []
    assert {each.result for each in bench.reached(5)} == {ReachResult.REFUSED}


def test_a_key_never_reaches_a_host_outside_its_list_by_a_redirect_either(bench: Bench) -> None:
    host, other = bench.outside.at(API), bench.outside.at(OTHER)
    key = bench.key(host)
    run = bench.run(host, keys=(key,))
    placeholder = run.placeholder(key)
    # In the place of the redirect's address, the service repeats the key it was sent
    sent_on = run.get(host, f"/to/{other}", Authorization=f"Bearer {placeholder}")
    assert (sent_on.status, sent_on.location) == (302, f"https://{other}/?key={VALUE}")
    del bench.outside.received[:]

    # However the address holds it, one that can't be read as a query included
    forms = ("/?key={}", "/?{}", "/?{}=1", "/?key={}&x=%zz", "/?key={};a=1", "/{}")
    followed = [run.get(other, form.format(each)).status for form in forms for each in (VALUE, placeholder)]
    followed += [run.get(other, Authorization=f"Bearer {each}").status for each in (VALUE, placeholder)]
    assert set(followed) == {403}
    # Nor named inside the tunnel to the key's own host
    assert run.get(host, Host=other, Authorization=f"Bearer {placeholder}").status == 400
    assert bench.outside.received == []


def test_a_run_reaches_its_own_hosts_alone_while_another_runs(bench: Bench) -> None:
    host, other = bench.outside.at(API), bench.outside.at(OTHER)
    first, second, nowhere = bench.run(host), bench.run(other), bench.run()
    for _ in range(2):
        assert [first.get(each).status for each in (host, other)] == [200, 403]
        assert [second.get(each).status for each in (host, other)] == [403, 200]
        assert [nowhere.get(each).status for each in (host, other)] == [403, 403]
    # Not at another port either
    assert first.get(f"{API}:{bench.secrets_port}").status == 403
    assert {each.host for each in bench.outside.received} == {host, other}

    outcomes = {(each.run, each.host): each.result for each in bench.reached(13)}
    assert outcomes[first.lease.run, host] is ReachResult.REACHED
    assert outcomes[second.lease.run, host] is ReachResult.REFUSED


def test_a_domain_is_all_its_hosts_at_the_web_s_ports_and_no_other(bench: Bench) -> None:
    run = bench.run("forms.example.com", domains=("example.com",))
    # Nothing answers there in these tests: 502 is let through, 403 isn't
    answers = {
        "example.com": 502,
        "www.example.com": 502,
        "a.b.example.com": 502,
        "notexample.com": 403,
        "example.com.example.org": 403,
        f"www.example.com:{bench.secrets_port}": 403,
    }
    assert {host: run.get(host).status for host in answers} == answers
    assert {host: run.get_in_clear(host if ":" in host else f"{host}:80").status for host in answers} == answers


def test_nobody_passes_without_a_run_s_token(bench: Bench) -> None:
    host = bench.outside.at(API)
    run = bench.run(host)
    signed, _, _ = run.given.token.rpartition(".")
    assert run.get(host, token="").status == 407
    assert run.get(host, token=f"{signed}.{'A' * 86}").status == 407
    assert bench.outside.received == []


def test_an_address_no_run_may_reach_is_refused_when_dialed(bench: Bench) -> None:
    # `secrets` itself listens there: were it dialed, it would answer
    here = bench.secrets_port
    hosts = [f"{name}:{here}" for name in ("127.0.0.1", "loopback.example.net", "as-ipv6.example.net")]
    hosts += [f"{METADATA}:80", "tailnet.example.net:80", "postgres:5432"]
    named, anywhere = bench.run(*hosts), bench.run(reach=Reach.EXTERNAL)
    for run in (named, anywhere):
        assert {host: run.get_in_clear(host).status for host in hosts} == dict.fromkeys(hosts, 502)
    assert anywhere.get(bench.outside.at(API)).status == 200
    results = [each.result for each in bench.reached(2 * len(hosts) + 1)]
    assert results.count(ReachResult.FAILED) == 2 * len(hosts)


def test_a_stopped_run_reaches_nothing_once_the_proxy_asks_again(asking_each_time: Bench) -> None:
    bench = asking_each_time
    host = bench.outside.at(API)
    stopped, going_on = bench.run(host), bench.run(host)
    assert stopped.get(host).status == 200
    lease = stopped.lease
    revoked = bench.jess.post("/runs/revoke", json={"run": str(lease.run), "token": lease.token})
    assert revoked.is_success
    assert stopped.get(host).status == 403
    assert going_on.get(host).status == 200


def test_with_secrets_down_nothing_passes(asking_each_time: Bench) -> None:
    bench = asking_each_time
    host = bench.outside.at(API)
    known, new = bench.run(host), bench.run(host)
    assert known.get(host).status == 200
    bench.stop_secrets.set()
    assert bench.secrets_stopped.wait(10)
    assert [run.get(host).status for run in (new, known)] == [503, 503]


def test_a_connection_can_t_stay_open_as_a_websocket(bench: Bench) -> None:
    host = bench.outside.at(API)
    run = bench.run(host)
    assert run.get(host, Upgrade="websocket", Connection="Upgrade", User_Agent="a run").status == 200
    [received] = bench.outside.received
    assert "upgrade" not in received.headers
    assert received.headers["user-agent"] == "a run"


@pytest.fixture
def home(tmp_path: Path) -> Iterator[HomeExitContainer]:
    with home_exit(tmp_path / "home") as container:
        container.tailnet(hosts=NAMES, patience=0.5)
        container.choose()
        yield container


def test_from_home_a_run_has_the_same_limits_and_only_tailscale_s_rule_hides_the_tailnet(
    tmp_path: Path, home: HomeExitContainer
) -> None:
    folder = tmp_path / "way out"
    folder.mkdir()
    jess = f"{SERVER}:443"
    with egress_bench(folder, home=home, by_home=True) as bench:
        host, other = bench.outside.at(API), bench.outside.at(OTHER)
        run = bench.run(host, jess)
        assert [run.get(host).status, run.get(other).status, run.get(host, token="").status] == [200, 403, 407]
        assert run.get_in_clear(other).status == 403
        # The page saw the computer at home, and nothing else was asked of it
        assert [(each.host, each.caller) for each in bench.outside.received] == [(host, "127.0.0.2")]
        assert home.forwarded() == [("home", host)]

        assert run.get_in_clear(jess).status == 502
        home.tailnet(rule="wide")
        # Jess's own address answers: the proxy's list can't refuse it, which is why Jess tries it (tech §5.5)
        assert run.get_in_clear(jess).status == 400

        home.tailnet(computer_on=False)
        home.until(lambda: not (home.desk / "answered").exists())
        assert run.get(host).status == 502
        assert len(bench.outside.received) == 1


def test_the_first_proxy_can_t_be_sent_to_the_way_out_from_home(tmp_path: Path, home: HomeExitContainer) -> None:
    folder = tmp_path / "way out"
    folder.mkdir()
    door = f"{home.door}:1055"
    with egress_bench(folder, home=home) as bench:
        host = bench.outside.at(API)
        run = bench.run(host, door)
        assert [run.get_in_clear(door).status, run.get(host).status] == [502, 200]
        assert [each.caller for each in bench.outside.received] == ["127.0.0.1"]
    assert home.forwarded() == []
