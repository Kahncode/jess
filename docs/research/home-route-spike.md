# Home route spike (M14)

Run on 30/12/26. Facts for [tech §5.4, §5.5]; evidence, not instructions.

**Tailscale does its part. The design as written doesn't hold:** a second iron-proxy "with the same policies and deny list" can't check where a request ends once it forwards to another proxy. Something else has to refuse private, tailnet and link-local addresses, which is a decision to take before building.

## How it was tried

The programs of the official images, as a normal user, without Docker: `tailscale/tailscale` 1.104.7 (`sha256:72c1e19e…31be4`) and the pinned iron-proxy 0.65.0. A local headscale 0.29.9 stood in for Tailscale's own service, and a second `tailscaled` for the computer at home. iron-proxy ran with the shipped `deploy/egress/` files and the real `secrets`, by `tests/egress_bench.py`.

## Tailscale

Userspace mode, no privilege, no `/dev/net/tun`, with `--outbound-http-proxy-listen` and `--socks5-server`.

| Tried | Result |
|---|---|
| A page through either proxy, out by the exit node | **Read**, in about 0.1 s |
| Joining with a single-use tagged key read from a file | Works. The key was then in neither the log nor the state folder |
| Starting again from the state folder, without a key | Works, the exit node still chosen |
| Names | Resolved by the computer at home, not by the server |
| The computer asleep (its program frozen) | Requests wait without an answer. `ExitNodeStatus.Online` still said yes after 45 seconds |
| The computer awake again | The next request went through |

- **"On" can't come from Tailscale's flag alone.** To go direct without waiting, Jess needs a short try of its own through the route, and a page that gets no answer from home must count as refused there.
- **`TS_NO_LOGS_NO_SUPPORT=true`** stops the logs Tailscale sends to its own servers.

## What Tailscale refuses by itself

| Target, asked of Tailscale's proxy | With the guide's rule, `autogroup:internet` alone | With a rule that allows everything, Tailscale's default |
|---|---|---|
| A public page | Read | Read |
| The computer at home, by tailnet address or name | No answer | **Reached** |
| An address of its own local network, directly or by a public name | No answer | No answer |

So the rule you paste protects you, until it is wrong or another one is wider. Rules add up: with the default rule kept beside it, the narrow one limits nothing.

## iron-proxy before `home-exit`

| The second proxy | A public page | The computer at home, `100.64.0.1` |
|---|---|---|
| Direct, as today (control) | (not tried) | Refused by the deny list |
| `upstream_proxy`, the shipped deny list | **Refused:** the list refuses the exit itself | Refused, for the same reason |
| `upstream_proxy`, the exit's own range off the list, all others on it | Read | **Reached**, though `100.64.0.0/10` is on the list |
| The same, with a small guard between it and the exit | Read | Refused by the guard |

- **Why:** with `upstream_proxy`, `upstream_deny_cidrs` is checked on the address of the next proxy, never on the target, which the next proxy resolves. Its example configuration says so. The code is the same in 0.66.1, the newest release.
- **No setting avoids it:** SOCKS5 is given the name as well, and a run's policy has no address to dial.
- On a server the exit is on a Docker network, in `172.16.0.0/12`, so that range would have to come off the list.
- **Checking the name first,** in `jess` or `secrets`, isn't enough: the name is resolved again at home, and whoever owns it can answer something else.

## Ways to go on

1. **A small guard of ours between the second proxy and `home-exit`.** It resolves the name, refuses it if any address is on the shipped deny list, and gives Tailscale the address, never the name. Tried as a prototype of 45 lines. `home-exit` is then reached by the guard alone. One more container, or one more program in the second proxy's.
2. **iron-proxy in `home-exit`'s own network, Tailscale with a real network interface.** iron-proxy dials by itself, so its list holds. `home-exit` then needs `NET_ADMIN` and `/dev/net/tun`, so it isn't hardened like the others. Not tried.
3. **Tailscale's rule alone,** checked by the guide's test and the self-check. Nothing of Jess's refuses these addresses, and a wider rule added later opens the tailnet until the next check.
4. **Have iron-proxy check the target itself,** by a change proposed to its authors. The home route waits for them.

**Chosen on 30/12/26:** the third, Tailscale's rule alone, checked by the guide's test and the self-check ([D191](../spec/decisions/d151-d200.md)).

## Left for a real tailnet

For the acceptance of M14 on a real server, once the route is built:

1. Follow the guide, and read a page that shows the address it sees: it must be your home's.
2. In Tailscale's admin console, no other rule may give `tag:jess-exit` more than the guide's. The default one allows everything to everyone, tagged devices included: narrow its source from `*` to `autogroup:member`. Then, through the route, ask for another device of the tailnet and for your router's page: neither may answer.
3. Put the computer to sleep. Note how long Tailscale still calls it online, and that a question is answered meanwhile. Wake it, and note when pages go by home again.
4. Restart the computer, then the server. The route must come back without a new key.
5. With the computer on, try the rule itself, as nothing else keeps the route out of the tailnet (D191). With the guide's rule alone, the guide's test passes. Put the default rule back wide, then run the test and `sudo jess doctor --security`: both must fail and name step 2. Narrow it again: both pass.

Not tried here: Tailscale's own servers, the image's start program (`containerboot`) under a read-only root, a computer behind a real router, a private network beyond the home's own.
