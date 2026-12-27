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
- **Not tried:** Playwright under these namespaces (M14, M19); nsjail, not needed.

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
