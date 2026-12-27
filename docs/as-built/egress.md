# The way out of the sandbox, as built

What code Jess runs may reach, and with which keys (M11b). The target: [tech §1.4](../spec/technical/01-backbone.md), D169. The sandbox itself isn't built yet, so no run has a way out yet: the tests and CI stand in for one.

## Who does what

- **`egress`** is [iron-proxy](https://github.com/ironsh/iron-proxy), the only container on the sandbox's network besides the sandbox. It asks `secrets` what each request's run may reach, and uses the answer for a second at most.
- **`jess`** says what a run may reach when it starts: `SecretsClient.start_egress`, with the run's lease. It gets the run's token for the proxy, and a placeholder for each key. `renew_egress` follows the lease, `revoke_run` ends it. Nothing calls the first two yet.
- **`secrets`** ([jess_secrets/egress/](../../jess_secrets/egress/__init__.py)) keeps that with the lease in the vault's file, signs the token and answers the proxy. The contract is [shared/egress_contract.py](../../shared/egress_contract.py).

The proxy calls `/egress-proxy/…` with a credential of its own, `egress_token`. `jess`'s credential is refused there, as that answer holds the keys' values, and the proxy's is refused everywhere else.

## What a run may reach

| Policy | Reaches |
| --- | --- |
| `none` | nothing |
| `named` | the hosts listed for the run, on their port, 443 unless another is named |
| `external` | any public address, with no key. Refused by `secrets` when the run has any of Jess's tools |

Whatever the policy, no private, loopback, link-local, carrier-grade, tailnet or metadata address, nor one of them written as IPv6. The list is `upstream_deny_cidrs` in [deploy/egress/config.yaml](../../deploy/egress/config.yaml), checked on the address dialed once the name is resolved.

| The run gets | When |
| --- | --- |
| 407 | it has no token, or a false one |
| 403 | its policy doesn't allow it, a key's placeholder is missing or wrong, or the run ended |
| 502 | the address is one no run may reach, or the service didn't answer |
| 503 | `secrets` doesn't answer |

## Keys

- **Which:** API keys and bot tokens of outside services. Never those Jess itself uses: Google's, Google Maps' and OpenRouter's.
- **Where:** a key goes to those of the run's hosts that its own list in the vault allows, over TLS. It takes its placeholder's place in a header or in the address, never in a body.
- **Without its right placeholder**, a request to such a host is refused. If a run has two keys for one host, each request needs both.
- **At the run's other hosts**, the key and its placeholder don't go out, for a service may repeat the key in a redirect. A request with one in a header fails (502); in an address, it is replaced by `removed`. The key is recognised by its longest stretch of letters, digits and `._~-`; one without 12 of them in a row is only given to a run whose hosts may all get it.
- **Uses** are in the vault's record of uses, with the run. The proxy reports them within a second, after the request.

What this doesn't do:

- **An answer isn't masked.** A service that repeats its caller's key in what it answers tells it to the run. Code that has it that way can disguise it and send it to another of its hosts. The proxy's own answers, logs and errors never hold a key.
- **A request in progress isn't cut** when its run is stopped; the next one is refused. It ends with the run's process, which the sandbox will kill. WebSockets are therefore off: the proxy removes `Upgrade`, or one would stay open for good.

## What was reached

For each request, the host, the method, the result (`reached`, `refused` or `failed`) and the status: never the path, nor anything it held. `secrets` keeps them until the worker recorded them in `run_reached` ([jess/commands/secrets/reached.py](../../jess/commands/secrets/reached.py)), with the vault's events. No screen shows them yet. A request without a run's valid token is in the proxy's log only.

## Keys of the proxy

`egress-keys` runs `python -m jess secrets create-egress-keys` at every start, with no network, and makes what is missing:

| Folder | Holds | Mounted by |
| --- | --- | --- |
| `config/egress-keys/` | the certificate authority the proxy opens TLS with, and what checks the runs' tokens | `egress` |
| `config/run-tokens/` | the key that signs the runs' tokens | `secrets` |
| `config/sandbox-ca/` | the authority's certificate alone | the sandbox, later |

The authority lasts 10 years and is made again 60 days before its end, at a start. iron-proxy takes its credential from its environment alone: [start.sh](../../deploy/egress/start.sh) reads it from a file there, so `docker inspect` doesn't show it.

## Tests

- [tests/test_egress_proxy.py](../../tests/test_egress_proxy.py) runs the real proxy with the shipped files, between the real `secrets` and an invented service: every line of [the spike's table](../research/sandbox-spikes.md), and the keys. It needs the proxy's program, named by `JESS_TEST_EGRESS_PROXY` or on the `PATH`, and is skipped without it. CI takes it out of the pinned image. With Docker: `docker create` that image, then `docker cp <container>:/usr/local/bin/iron-proxy .` (Linux only).
- `tests/test_secrets_egress.py`: what `secrets` gives and refuses. `tests/test_compose.py`: who mounts what.
- CI's `stack` job tries the networks: from the sandbox's, nothing answers but the proxy.
- The [self-check](stack.md#jess-doctor---security) covers a running server.

**To take a new release of iron-proxy**, change the image in `deploy/compose.yaml`; Dependabot proposes it. `tests/test_egress_proxy.py` must pass.
