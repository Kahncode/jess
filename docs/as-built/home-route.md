# Going out from home

How Jess searches and reads pages through a computer at your home once you set it up, and what keeps it out of your
tailnet (M14). The target: [tech §5.5](../spec/technical/05-connectors.md), [D36](../spec/decisions/d001-d050.md),
[D181 and D191](../spec/decisions/d151-d200.md). What was tried first: [the spike](../research/home-route-spike.md).
Only Jess's own [searches and pages](web-research.md#the-route) go this way. Migration 0105.

## Who does what

| Part | Does |
| --- | --- |
| `home-exit` | Tailscale, the official image pinned by digest: a device of its own in your tailnet, `jess-exit`, that sends what it is given out through the computer you picked. Run by [start.sh](../../deploy/home-exit/start.sh) |
| `egress-home` | the second [proxy](egress.md#the-second-proxy), which alone reaches `home-exit` |
| `secrets` ([home_exit.py](../../jess_secrets/home_exit.py)) | takes the Tailscale key, hands it and your choice of a computer to `home-exit`, reads what it says, and asks the host to start or remove both containers |
| the host ([home_route/](../../host/jess_host/home_route/)) | does what `secrets` asked: `jess home-route` |
| `jess` | the route of each search and page (`jess/web/route.py`), the test and the probe (`jess/web/home/`), the card and what is kept (`jess/commands/home_route/`, table `home_routes`), and `/api/home-route` |

Neither container exists until you give a key: both have the Compose profile `home-route`. What `jess` and `secrets` say
to each other of it is in [shared/home_contract.py](../../shared/home_contract.py).

## The containers and their networks

- **`home-exit`** runs as `JESS_UID:JESS_GID` with no privilege: Tailscale works in userspace, without `NET_ADMIN` or
  `/dev/net/tun`. Its file system is read-only, but for `/tmp` in memory and `state/home-exit/`. It is healthy while
  Tailscale runs, joined or not, your computer on or not.
- **It joins** with shields up, so nobody in the tailnet can call it, without access to the computer's local network,
  and without the routes others announce. Tailscale's logs to its own servers are off (`TS_NO_LOGS_NO_SUPPORT`). If it
  isn't tagged `tag:jess-exit`, it leaves at once: it could reach all that your own devices can.
- **Its door,** where `egress-home` calls, is open only while the computer answers. If it doesn't take a connection
  within 5 seconds, or its `nc` ended, it is closed, the log says so and the next try starts again. Behind it,
  Tailscale's proxy goes out from the server itself, to any address, whenever it has no computer to go through.
- **Networks:** `home-exit`, internal, where the host has no address, holds `egress-home` and `home-exit` (at
  `192.0.2.3`) alone. `home-exit-internet` holds `home-exit` alone. `egress-home` is also on `sandbox` and
  `egress-secrets`, as `egress` is, and on none that reaches the internet.

## The folder in memory

`secrets` and `home-exit` share no network, only the volume `home-exit-desk`, in memory, at `/run/jess/home-exit`. No
other container mounts it.

| File | Written by | Holds |
| --- | --- | --- |
| `key` | `secrets` | the Tailscale key, until `home-exit` used it and deletes it. It is never on the disk, in the vault or in a log |
| `choice` | `secrets` | the address of the computer you picked, deleted once used |
| `status.json` | `home-exit` | what Tailscale says, every few seconds. Older than a minute, `home-exit` counts as not running |
| `answered` | `home-exit` | there only while the computer answered the last try, made about every 15 seconds. Written once the door took a connection, so a request sent as soon as it is there gets in; deleted before the door closes |
| `problem` | `home-exit`, `secrets` | why it isn't in your tailnet: `key_refused` or `key_untagged`; from `secrets`, `not_started`, when the key was deleted unused |

Another key, given while Jess is in a tailnet, makes it leave that one first: a new device joins, and a key that is
refused leaves it in none. If Tailscale can't log out, `home-exit` deletes its state and starts again with the new key.
"Leave my tailnet", in the guide as soon as a key was given, does the same as turning the route off.

So "on" means that the computer answered a few seconds ago. Tailscale's own flag still says online long after a computer
went to sleep.

## Starting and removing them

1. `secrets` writes `vault/home-route.json`, on when it is given a key, off when you turn the route off.
2. `jess-home-route.path`, a systemd path unit, sees it and runs `jess home-route`. That takes the updater's lock,
   waiting up to 15 minutes, then reads the file without following a link and deletes it, whatever it says.
3. **On:** `COMPOSE_PROFILES=home-route` in `config/.env`, then both containers are started, Tailscale's image
   downloaded if it isn't there. Every later start of the stack, an update's included, takes them along. If they can't
   start and the route wasn't on before, it is turned off again as below, so the next update isn't stopped by them.
   While an interrupted update or going back to a time needs finishing, nothing is turned on.
4. **Off:** `COMPOSE_PROFILES` is emptied, the containers are removed and what is in `state/home-exit/` is deleted.
   `jess-exit` stays in Tailscale's list until you remove it there.

**When it can't,** the reason is in the journal, and the host leaves an empty file, `vault/home-route.failed`, unless
you asked for something else meanwhile. `secrets` then deletes the key that waits, and the guide says to try again
(`not_started`). It does the same with a key that nothing took within an hour. It looks at each read and every minute.
While `home-exit` runs, it takes the key itself, whatever the host couldn't do.

`state/home-exit/` is what makes `home-exit` the same device after a restart, without a key. It is in no backup and no
snapshot: after `jess restore` on a new server, set the route up again. The journal has it under `jess-home-route`.

## Which route

`route_now` decides for each search and each page: from home when the route is turned on and `secrets` says that the
computer its test passed with is on, from the server otherwise, also when `secrets` doesn't answer. What gets no answer
from home, or a refusal, is asked once from the server ([how](web-research.md#the-route)).

## The guide and its test

The [guide](../../web/src/guides/home-route.ts) is in Settings, Tools and models, Browse from home, and in the
onboarding, where it is optional. Step 1 lets your computer pass traffic on. Step 2 gives Tailscale the rule, which also
narrows its default one to `autogroup:member`, and Jess the key. Step 3 picks the computer.

`POST /api/home-route/test` alone turns the route on, and turns it off when it fails. In order:

| It fails with | When |
| --- | --- |
| `not_joined` | `home-exit` isn't in your tailnet, or doesn't run |
| `computer_off` | the computer isn't offered any more, or doesn't answer within 15 seconds |
| `no_answer` | a page that shows the address it sees (`web.seen_at`) didn't answer by one of the two routes, or the second proxy doesn't |
| `same_address` | that page sees the same address by both |
| `tailnet_reached` | Jess's own address in your tailnet answered through the route, on port 443. It is tried by its name, and by number when `home-exit` sees this server |

These tries skip Jess's own check of addresses on purpose, in runs of the sandbox with no tool and no key. If nothing
can be run, the test fails as an error and the route stays as it was.

## The card

One Inbox card proposes the route, once ever: at the end of a research in which a site or every search engine refused
the server, once the onboarding is finished. "Set it up" opens the guide. Whatever you answer, it never comes again.
Turning the route on, even once, counts as knowing of it.

## The self-check

`jess doctor --security` has two results for it ([all checks](self-check.md#jess-doctor---security)):

- **`home-route`:** the two containers mount, publish and join nothing but the above, and nobody else is on their
  networks or mounts their folders.
- **`home-route:rules`:** `python -m jess home-probe`, in the `api` container, tries Jess's own address in the tailnet
  again, and that a site still sees another address than the server's. While the computer is off nothing goes out that
  way, so it tries neither and says so. A failure names step 2. It never undoes an update: the rule is yours, not the
  release's.

## What isn't protected

- **Only Tailscale's rule stops a public name that leads into your tailnet** (D191).
  [Jess's own check](web-research.md#which-addresses) refuses addresses that aren't public and names such as `.ts.net`,
  but doesn't know where another name leads, and the second proxy can't tell.
- **A rule widened later** opens your tailnet to a run until a self-check finds it, which it does only while the
  computer is on. It then says so, but doesn't turn the route off.
- **The local network at home** is kept out by Tailscale's setting. The test doesn't try it.

## Tests

- `tests/test_home_route.py`: the route of pages and searches, the test and the card.
  `tests/test_home_route_security.py`: what holds whatever a page or a rule does.
- `tests/test_home_exit.py`: the real `start.sh`, with a stand-in for Tailscale's programs (`tests/fake_tailscale/`),
  also with a door that is slow to listen or can't: `answered` waits for it. `tests/test_egress_proxy.py` puts the real
  second proxy before it: the same tokens and hosts, a tailnet that only Tailscale's rule hides, and nothing let through
  once the computer is off. [It needs the proxy's program](egress.md#tests).
- `tests/test_secrets_home_exit.py`: `secrets`' side, a key that is kept nowhere and what Tailscale says, read with
  care. `tests/test_compose_egress.py`: both containers and their networks in the Compose file.
- CI's `stack` job runs `tests/home_route_stack.py` on the production stack, with the same stand-in in `home-exit`
  (`tests/e2e/home-route.yaml`): a page by each route with the computer on, then off, and Jess's own address under a
  rule too wide. Before that, it opens and closes the door with the functions of `start.sh` in the pinned Tailscale
  image, since every other test has a stand-in for its `nc`.
- In development, no `home-exit` runs: to see the screens, make the folder `home_exit.folder` names in
  `jess_secrets/config/config.local.yaml`, and write in it what `start.sh` would.
- `host/tests/test_home_route.py`: `jess home-route`, on a fake server. `host/tests/test_doctor_home_route.py`: the
  self-check.
- Not tried by a test: Tailscale itself with a real tailnet. What to try by hand is in
  [the spike](../research/home-route-spike.md#left-for-a-real-tailnet).
