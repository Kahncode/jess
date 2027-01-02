# Sandbox

Where Jess runs programs, in a container that holds nothing of yours, each run cut off from the others and from the
server (M11b). The target: [tech §1.6, §1.8](../spec/technical/01-backbone.md), [D26](../spec/decisions/d001-d050.md),
[D169 and D185](../spec/decisions/d151-d200.md); what was tried first:
[sandbox-spikes.md](../research/sandbox-spikes.md). What the agents' tools do with it: [code and files](workspaces.md),
and [the script library](scripts.md).

| Where | What |
| --- | --- |
| [jess_sandbox/](../../jess_sandbox/__init__.py) | the container's program, of the standard library alone, and its image, which has the library that [searches the web](web-research.md#searching) for the runs |
| [shared/sandbox_frames.py](../../shared/sandbox_frames.py) | what Jess and the container say to each other |
| [jess/sandbox/](../../jess/sandbox/__init__.py) | Jess's side: `Sandbox.run`, and the probe |
| [deploy/sandbox/seccomp.json](../../deploy/sandbox/seccomp.json) | the seccomp profile |
| [jess-sandbox.apparmor](../../host/jess_host/install/jess-sandbox.apparmor) | the AppArmor profile, with the host tools, which [load it](updater.md#folders-and-secrets) |

## Running a program

```python
ended = await Sandbox(settings.sandbox).run(
    Program(("python3", "count.py"), files={"count.py": b"..."}, limits=Limits(seconds=60)),
    for_chat=True,
    on_message=answer,
)
ended.reason, ended.exit_code, ended.out, ended.err, ended.files
```

- **Jess opens the connection**, on the `jess-sandbox` network, with the token of `config/secrets/sandbox_token`, and
  the run lives as long as it. Cancelling `run` is Stop: the connection closes and the sandbox kills the run's first
  process, with which the kernel ends every other. A Jess that is silent for 20 seconds ends its run too.
- **Files** go in and come back as a tar. Of what comes back, only regular files inside the folder are kept: no link,
  device or path that leaves it. A file the program made unreadable comes back too; one that can't be packed is left
  out, and the run's error output says so.
- **Messages:** the run's open file number `JESS_CHANNEL` is a socket. Each line written there reaches `on_message`, and
  what it returns comes back as a line. A line over 1 MB, or more than 4 MB of answers the run doesn't read, ends it.
  What `on_message` raises ends it too, and comes out of `run` as it is. `says=` gives lines that Jess sends by itself,
  as they come: [an MCP server](services.md#in-the-sandbox) is spoken to with both. A script calls
  [Jess's tools](scripts.md#jesss-tools-in-a-script) this way.
- **Variables:** a run gets `PATH`, `HOME`, `TMPDIR`, `LANG`, Python's two, git's settings and `JESS_CHANNEL`. Jess may
  set `LANG`, `LC_ALL` and `TZ`, and `JESS_KEY…` to a key's placeholder and nothing else
  ([an MCP server](services.md#in-the-sandbox) finds it under its own name); any other name is refused
  (`jess_sandbox/asked.py`).
- **A way out** (`way_out=`, the run's token of [egress](egress.md)): without it, a run has no network at all.
  - With it, the program finds a proxy on its own loopback, and the certificate authority to trust, in its variables.
  - The first process of the run opens that socket and hands it to the service, which answers there and passes each
    connection on to `egress`, or to [`egress-home`](egress.md#the-second-proxy) when Jess started the run with
    `route=home`, adding the token (`jess_sandbox/way_out.py`). So the run still has no interface but its loopback, and
    never sees its token.
  - The proxy is the only address the service connects to for it.
- **Why it ended** (`Reason`): by itself, with its exit code and files, or by a limit, with what it had printed.
- **When the container isn't there**, Jess tries for 20 seconds, longer than its nightly restart takes, then raises
  `SandboxUnavailableError`, as it does at once when the container refuses its token or stops halfway. A run asked for
  with a limit too high or a variable never given raises `RunRefusedError`.

| Limit | Default | At most | Held by |
| --- | --- | --- | --- |
| time | 2 minutes | 30 minutes | the service |
| memory its processes map | 512 MB | 1 GB | the kernel for each process, the service for all together, every quarter of a second |
| processes and threads | 128 | 200 | the kernel, in the run's user namespace |
| what it prints | 1 MB | 10 MB | the service |
| files | 256 MB | 512 MB | the size of `/work`, `/tmp` and `/dev/shm`, each |

The container's own limits (3 GB, 2 processors, 1,024 processes) hold all runs together. When its memory is full, the
kernel ends a run, never the service.

The service counts the memory that processes map, all that `/proc` tells of another's.

- The calls made to hold memory without mapping it are refused to every run: `memfd_create`, `memfd_secret`, and System
  V's shared memory, messages and semaphores.
- A program that needs a file in memory has `/dev/shm`.
- Two things are in no process's figures, and the container's 3 GB is their only limit: what waits in sockets and pipes,
  and shared memory with no file that a program has written and then let go of.
- Files in `/work`, `/tmp` and `/dev/shm` are in memory too, and count toward the 3 GB under their own limit in the
  table.

So a run that sets out to can fill the container, and the kernel may then end another run in its place. That is accepted
(D185): it reaches no data and not the server. A cgroup for each run is the way to close it.

## Places

`JESS_SANDBOX_RUNS` in `config/.env`, 4 by default and 2 at least, is how many run at once. Background work gets half,
so a chat always finds a place unless chats took them all, and a chat that waits goes before background work that waits
(`jess_sandbox/places.py`).

A [browser](website-actions.md#the-browser-in-the-sandbox) takes up to 1 GB for minutes: it has one place of its own,
and takes none of these.

## What a run can't do

`python -m jess sandbox-probe` tries each from inside runs, and says which hold.
[`jess doctor --security`](self-check.md#jess-doctor---security) reads it.

- See another run's files or processes.
- Find a variable, folder, secret or open file of yours or of a container.
- Reach an address, by name or by number. It has no network interface but its own loopback, where a run given
  [a way out](#running-a-program) finds the proxy.
- Write outside `/work`, `/tmp` and `/dev/shm`.
- Gain a capability, or make a user namespace, a mount namespace or a mount.
- Take over another process, or find one of its own that isn't held to its limits.
- Go past its time, processes, files or output, or the memory its processes map.
  [Not all memory is counted](#running-a-program).

The probe tries the first three and the capabilities in a run with a browser's limits too, and that a browser shows a
page there and leaves nothing for the next one. The names of these rules say so.

bubblewrap's command is in `jess_sandbox/confine.py`: what a run sees is what is listed there. A run has a user
namespace, not a Unix user of the server's: that would take a privilege the container doesn't have. All runs are the
container's own user, `47610`, which owns no file on the server.

## The settings

The service looks at what the kernel says it has (`jess_sandbox/checks.py`), and doesn't start with a weaker setting,
which it names in its log: its user, capabilities, `no-new-privileges`, the read-only root, seccomp, AppArmor where the
server has it, the limits, the size of `/tmp`, what is mounted, and a run set apart for real. An installation or an
update whose sandbox doesn't start isn't healthy.

- **Seccomp:** Docker's default profile, from
  [moby/profiles](https://github.com/moby/profiles/blob/main/seccomp/default.json), and one entry at its end with the
  six calls bubblewrap needs: `clone`, `mount`, `pivot_root`, `sethostname`, `umount2`, `unshare`.
  - A run can't use them: it has no capability, and may make no namespace.
  - Six of Docker's are taken out, which are some of the ways to hold memory that no process maps,
    [not all](#running-a-program): `ipc`, `memfd_create`, `memfd_secret`, `msgget`, `semget`, `shmget`. So are the two
    with which a process takes over another: `ptrace` and `process_vm_writev`.
  - A debugger doesn't work in a run.
- **Limits on every process of a run:** the program's are also set on the two processes started before it, bubblewrap's
  first and `inside.py`, so that taking one over gives nothing more, on a server without AppArmor too.
- **AppArmor:** Docker's default profile, but for bubblewrap's mounts, each allowed only where bubblewrap makes it, and
  for a process that writes in another, which is refused. A folder added to a run's command is added there, and so may
  be a mount of a new bubblewrap: with `audit mount,` in place of the mounts, the kernel's log lists what it makes.
- **`systempaths=unconfined`:** Docker covers parts of `/proc`, and the kernel then refuses a run its own `/proc`. The
  AppArmor profile closes those parts instead.
- **Each night at 05:00 UTC**, or as soon after as no run is going on, the service ends and Docker starts it again,
  clean.
- **The image has the script library's tools:** ruff, pyright with its Node.js, pytest and Pydantic, installed by hash
  from [the library's own lock](../guides/scripts.md#changing-what-a-new-instance-starts-with). Any program may use
  them, and the library that [searches the web](web-research.md#searching), installed by hash from the `sandbox` group
  of `uv.lock`.
- **Node and npm** on the `PATH` are those that come with these tools, for
  [the MCP servers written for Node](services.md#in-the-sandbox). The build checks that both start.
- **Chromium**, with Playwright and a font, for
  [what Jess does on websites](website-actions.md#the-browser-in-the-sandbox). The build opens a page with them.
- **The image is pinned:** Python and uv by digest, which Dependabot moves, and Debian's packages by a day of its
  archive, `DEBIAN_DAY` in the [Dockerfile](../../jess_sandbox/Dockerfile), which nothing moves by itself.

## Tests

`tests/test_sandbox.py` runs the client and the service with a stand-in for bubblewrap: files, messages, limits, Stop,
the lease, places, and what is refused.

- `tests/test_sandbox_runs.py` does so for what surrounds the program: the limits of the process that starts it, files
  made unreadable, what `on_message` raises, and a run stopped while it starts.
- `tests/test_sandbox_way_out.py` covers the way out: the token added, never shown to the run, and nothing without one.
- `tests/test_code_egress.py` tries it with [the real proxy](egress.md#tests).
- `tests/test_sandbox_restart.py` covers when the nightly restart is due, and that it waits for the runs going on.
- What only the namespaces hold is tried by CI's `stack` job on the real container: the profile in force, the probe,
  Stop with a process that detached itself ([stopped.py](../../tests/sandbox/stopped.py)), and each setting weakened in
  turn ([weakened.py](../../tests/sandbox/weakened.py)).
- [website.py](../../tests/sandbox/website.py) tries [the browser](website-actions.md#tests) there, on a test site.
- [weakened_stack.py](../../tests/sandbox/weakened_stack.py) weakens what the container can't see from inside, and the
  proxy's settings: the self-check must name each.
