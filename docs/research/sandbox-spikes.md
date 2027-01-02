# Sandbox and egress spikes (M11b)

Run on 27/12/26. Facts for [tech §1.4, §1.6]; evidence, not instructions.

## Isolation: bubblewrap inside the hardened container

A throwaway container as a normal user, with a read-only root, `cap_drop: ALL`, `no-new-privileges`, limits on processes and memory, and a tmpfs. Tried on Docker Desktop (Linux 7.0, arm64, no AppArmor) and on a Debian 13 server (Linux 6.12, amd64, AppArmor), both Docker 29.10.

| Container settings | Without AppArmor | With AppArmor |
|---|---|---|
| Docker's default seccomp profile | No permission to create a namespace | The same |
| Default profile plus `clone`, `clone3`, `unshare`, `setns`, `mount`, `umount2`, `pivot_root`, `sethostname` | Mounting a new `/proc` is refused | Any mount is refused |
| The same, and `systempaths=unconfined` | **Works** | Any mount is refused |
| The same, and `apparmor=unconfined` | | **Works** |

In the working cases a run had its own process list, only the environment it was given, no `/etc/passwd`, `/home` or `/srv`, a read-only `/usr`, and a network namespace of its own, without the container's `eth0`.

- **AppArmor:** Docker's profile refuses mounts. Turning it off works; a profile of our own that allows these mounts, loaded by the host tools as root, should too, and was not tried.
- **The price:** `systempaths=unconfined` removes Docker's masking of parts of `/proc` and `/sys` for the container. A run sees only the `/proc` bubblewrap mounts for it.
- **Not tried:** nsjail, not needed. Chromium: [below](#chromium-in-a-run-m19).

## Egress: iron-proxy

v0.65.0 (18/12/26, Apache 2.0, Go, one binary), run with its tenancy mode: each run has a signed token, and the proxy asks an address of ours what that token may do. A small server stood in for `secrets`, answering for a second at most.

| Tried | Result |
|---|---|
| A host the run may reach, with its placeholder | Reached, with the real value in its place |
| A host it may not reach, or one only another run may | 403 |
| A run that may reach nothing | 403 |
| No token | 407 |
| The metadata address, a container's name, a public name that resolves to loopback, each allowed by its rules | Refused when dialing (502), private ranges being on the proxy's deny list |
| Around the proxy | No route |
| 2 seconds after our address refused the token | 403 |

- **An unknown placeholder is sent as it is.** It holds no secret, but the spec wants a refusal: `require` on the secret refuses a request without the right one. Its documentation says so; not tried.
- **Private ranges** are not refused by default, only loopback and metadata: they go in `upstream_deny_cidrs`.
- **Forwarding to another proxy** exists (`upstream_proxy`), for the whole proxy and not per run, so the home route (M19) needs a second one.
- **It opens TLS,** so the sandbox trusts its certificate authority.

## Chromium in a run (M19)

Run on 02/01/27, on amd64, with Playwright 1.66.1 and its own headless Chromium 161. Two walls of a run were set on the
process by hand: its limits, and a seccomp filter that refuses the calls the shipped profile takes out or never gives
(`memfd_create`, `memfd_secret`, `ptrace`, `process_vm_writev`, `shmget`, `msgget`, `semget`, `setns`, `clone3`), on a
machine that refuses user namespaces.

| Tried | Result |
| --- | --- |
| Chromium with its own sandbox | Doesn't start: "No usable sandbox!" It needs a user namespace, or a setuid helper that `no-new-privileges` stops |
| With `--no-sandbox` | **Works**, with each of these calls refused |
| 512 MB for each process (`RLIMIT_DATA`) | Playwright's driver, a Node program, doesn't start |
| 1 GB for each process | **Works** |
| Without a font or its settings, as a run sees no `/etc/fonts` | Chromium ends at the first page with text |
| With `FONTCONFIG_FILE` naming settings under `/usr` | **Works** |
| Debian's Chromium 156 with the same Playwright, in the sandbox's image | **Works**: a page's text and its picture |

**Memory of a session**, all its processes together, as the sandbox counts it (`jess_sandbox/watch.py`), every quarter
of a second:

| At | MB |
| --- | --- |
| the start, with an empty page | 165 |
| an article of an encyclopedia | 235 |
| the front page of a newspaper | 260 to 350 |
| a heavy one, which hadn't finished loading after 15 seconds | 375 to 490 |

**Then on the real containers:** a Debian 13 machine with AppArmor, Docker 26.1, the production Compose file and the
sandbox's image, with Debian's Chromium 156, under the shipped seccomp and AppArmor profiles, bubblewrap and the proxy.

| Tried | Result |
| --- | --- |
| A form on a test site, filled and sent through the proxy | **Works**, sent once |
| A redirect to the clouds' metadata address, and a form that sends to a container | Refused, and shown to the run |
| Cookies and storage in the next session | None |
| Stop, with a page open | 7 processes of the browser, then none |
| The sandbox's rules, tried in a run with a browser's limits | All hold |
| The whole container, with that small page open | 248 MB |

The heavier pages of the table above were not opened there.

- About 90 threads and processes, under the 200 of a run.
- Turning off Chromium's isolation of sites saved nothing.
- **What holds a page is then the run,** and giving it more rights so that Chromium holds it too would weaken every
  run's walls for one (D222).
