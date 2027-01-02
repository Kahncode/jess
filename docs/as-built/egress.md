# The way out of the sandbox, as built

What code Jess runs may reach, and with which keys (M11b). The target: [tech §1.4](../spec/technical/01-backbone.md),
D169. How a run [in the sandbox](sandbox.md#running-a-program) gets there, and
[which tools ask for it](workspaces.md#what-code-may-reach).

## Who does what

- **`egress`** is [iron-proxy](https://github.com/ironsh/iron-proxy), the only container on the sandbox's network
  besides the sandbox and, once you set up [browsing from home](home-route.md), [its twin](#the-second-proxy). It asks
  `secrets` what each request's run may reach, and uses the answer for a second at most.
- **`jess`** says what a run may reach when it starts: `SecretsClient.start_egress`, with the run's lease.
  - It gets the run's token for the proxy, and a placeholder for each key.
  - `renew_egress` follows the lease, `revoke_run` ends it.
  - `jess/commands/workspaces/way_out.py` calls the first two, for one program of a run at a time: a tool's, on the
    hosts you allowed, [a script's](scripts.md#services), on those it declares (both `jess/tools/ways_out.py`),
    [an installation of packages](scripts.md#packages), on the package index alone, one that
    [goes to the web](web-research.md), to the hosts of that search or page alone,
    [an MCP server](services.md#in-the-sandbox), to the hosts on its card, or
    [a browser](website-actions.md#what-a-page-cant-do), to the site of its approved action.
  - `widen_egress` adds hosts to a run that has some and no key: what a page of the browser asks for, once `jess` said
    it may.
- **`secrets`** ([jess_secrets/egress/](../../jess_secrets/egress/__init__.py)) keeps that with the lease in the vault's
  file, signs the token and answers the proxy. The contract is
  [shared/egress_contract.py](../../shared/egress_contract.py).

The proxy calls `/egress-proxy/…` with a credential of its own, `egress_token`. `jess`'s credential is refused there, as
that answer holds the keys' values, and the proxy's is refused everywhere else.

## What a run may reach

| Policy | Reaches |
| --- | --- |
| `none` | nothing |
| `named` | the hosts listed for the run, on their port, 443 unless another is named. For [an approved action on a website](website-actions.md#what-a-page-cant-do), also whole domains, at ports 80 and 443 |
| `external` | any public address, with no key. Refused by `secrets` when the run has any of Jess's tools |

Whatever the policy, no private, loopback, link-local, carrier-grade, tailnet or metadata address, nor `192.0.2.0/24`,
where `home-exit` is, nor one of them written as IPv6. [The second proxy](#the-second-proxy) can't promise it. The list
is `upstream_deny_cidrs` in [deploy/egress/config.yaml](../../deploy/egress/config.yaml), checked on the address dialed
once the name is resolved.

| The run gets | When |
| --- | --- |
| 407 | it has no token, or a false one |
| 403 | its policy doesn't allow it, a key's placeholder is missing or wrong, or the run ended |
| 502 | the address is one no run may reach, or the service didn't answer |
| 503 | `secrets` doesn't answer |

## Keys

- **Which:** API keys and bot tokens of outside services. Never those Jess itself uses: Google's, Google Maps' and
  those of [the places its models come from](models.md#models-and-costs).
- **Where:** a key goes to the run's hosts, over TLS. Its own list in the vault must allow every one of them, or
  `secrets` refuses the run (D174): a service may repeat the key in a redirect, and the proxy can't find it in every
  form an address holds it. So a script that uses the keys of two services needs a run for each. It takes its
  placeholder's place in a header or in the address, never in a body.
- **Without its right placeholder**, a request to such a host is refused. If a run has two keys for one host, each
  request needs both.
- **Uses** are in the vault's record of uses, with the run. The proxy reports them within a second, after the request.

What this doesn't do:

- **An answer isn't masked.** A service that repeats its caller's key in what it answers tells it to the run. The run
  can send it to no other host than those that may get it, but it can hand it back in its result. The proxy's own
  answers, logs and errors never hold a key.
- **A request in progress isn't cut** when its run is stopped; the next one is refused. It ends with the run's process,
  which the sandbox kills. WebSockets are therefore off: the proxy removes `Upgrade`, or one would stay open for good.

## The second proxy

`egress-home` runs only with the [home route](home-route.md): the same image, settings, keys and credential as `egress`,
for the runs that go out from your home. `jess` names the route when it starts a program, and `jess_sandbox/way_out.py`
takes its requests to one proxy or the other; the program never knows which.

- **What differs,** made by [start.sh](../../deploy/egress/start.sh) at its start: every request goes on to `home-exit`,
  and `192.0.2.0/24`, `home-exit`'s network, is off its list. It is on no network that reaches the internet.
- **It checks the same tokens and hosts,** and asks `secrets` in the same way.
- **It can't check where a page leads.** With a next proxy, iron-proxy compares its list with that proxy's address,
  never with the page's. [Tailscale's rule](home-route.md#what-isnt-protected) does that part (D191).

## What was reached

For each request, the host, the method, the result (`reached`, `refused` or `failed`) and the status: never the path,
nor anything it held.

- `secrets` keeps them until the worker recorded them in `run_reached`
  ([jess/commands/secrets/reached.py](../../jess/commands/secrets/reached.py)), with the vault's events.
- Code that must act on them is declared with `@follow_reached` there, and is called once for each batch, in the
  transaction that records it: that is how a host [an MCP server](services.md#in-the-sandbox) was refused is offered to
  you.
- No screen lists them yet.
- A request without a run's valid token is in the proxy's log only.

## Keys of the proxy

`egress-keys` runs `python -m jess secrets create-egress-keys` at every start, with no network, and makes what is
missing:

| Folder | Holds | Mounted by |
| --- | --- | --- |
| `config/egress-keys/` | the certificate authority the proxy opens TLS with, and what checks the runs' tokens | `egress`, `egress-home` |
| `config/run-tokens/` | the key that signs the runs' tokens | `secrets` |
| `config/sandbox-ca/` | the authority's certificate alone | `sandbox` |

The authority lasts 10 years and is made again 60 days before its end, at a start. iron-proxy takes its credential from
its environment alone: [start.sh](../../deploy/egress/start.sh) reads it from a file there, so `docker inspect` doesn't
show it.

## Tests

- [tests/test_egress_proxy.py](../../tests/test_egress_proxy.py) runs the real proxy with the shipped files, between the
  real `secrets` and an invented service: every line of [the spike's table](../research/sandbox-spikes.md), the keys,
  and [the second proxy](#the-second-proxy). It needs the proxy's program, named by `JESS_TEST_EGRESS_PROXY` or on the
  `PATH`, and is skipped without it. CI takes it out of the pinned image. With Docker: `docker create` that image, then
  `docker cp <container>:/usr/local/bin/iron-proxy .` (Linux only).
- [tests/test_code_egress.py](../../tests/test_code_egress.py): the same proxy, from a tool's call: a script uses a key
  by its placeholder and can't send it to another host, a run that names no host reaches nothing, and a download taints
  its run. Skipped without the program too.
- [tests/test_hostile_package.py](../../tests/test_hostile_package.py): the same proxy, with a package that means harm
  in a script, and a skill that orders what you know sent out: neither gets past the hosts allowed. Skipped without the
  program too.
- `tests/test_secrets_egress.py`: what `secrets` gives and refuses. `tests/test_compose.py`: who mounts what.
- CI's `stack` job tries the networks: from the sandbox's, nothing answers but the proxy. It also weakens the proxy's
  settings, and the self-check must [name each](sandbox.md#tests).
- The [self-check](self-check.md#jess-doctor---security) covers a running server.

**To take a new release of iron-proxy**, change the image in `deploy/compose.yaml`; Dependabot proposes it.
`tests/test_egress_proxy.py` must pass.
