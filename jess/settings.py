from functools import cache
from pathlib import Path
from typing import Self

from pydantic import Field, HttpUrl, field_validator, model_validator

from shared.core.config import DatabaseSettings, Section, Settings


class ApiSettings(Section):
    host: str = "127.0.0.1"
    port: int = Field(default=8080, ge=1, le=65535)


class AdminSettings(Section):
    """The admin API, for the host updater alone, on a port of its own that the tailnet proxy never reaches."""

    host: str = "127.0.0.1"
    # 0: a port the OS picks, as in tests
    port: int = Field(default=8081, ge=0, le=65535)
    # The file holding the updater's token. None, missing or empty: every admin request is refused
    token_file: Path | None = None


class WorkerSettings(Section):
    # Jobs run at once by one worker: agent runs, scripts and the solver (tech §1.8)
    concurrency: int = Field(default=8, ge=2)
    # And of those, agent runs: fewer, so scripts and the solver always find room
    agent_runs_at_once: int = Field(default=4, ge=1)
    # The worker writes a tick this often; readiness calls it stale once its last tick is older than `stale_after`
    tick_interval_seconds: float = Field(default=15, gt=0)
    stale_after_seconds: float = Field(default=60, gt=0)
    # A file the worker touches after each tick it records, so a container health check sees it without the
    # database (`python -m jess healthcheck worker`). None: no file, as in development and tests
    heartbeat_path: Path | None = None
    # The gentle restart (tech §3.1): wakes whose run calls a model start this long after the worker is up (from M6),
    # and at most this many catch-ups (wakes that came due while Jess was offline) run at once
    model_wakes_after_start_seconds: float = Field(default=120, ge=0)
    catch_ups_at_once: int = Field(default=3, ge=1)

    @model_validator(mode="after")
    def _room_beside_agents(self) -> Self:
        if self.agent_runs_at_once >= self.concurrency:
            msg = "worker.agent_runs_at_once must be lower than worker.concurrency: scripts need room too"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _stale_after_a_missed_tick(self) -> Self:
        # Shorter than the interval, readiness would call a healthy worker stale between two ticks
        if self.stale_after_seconds <= self.tick_interval_seconds:
            msg = "worker.stale_after_seconds must be longer than worker.tick_interval_seconds"
            raise ValueError(msg)
        return self


class WebSettings(Section):
    # The built web app (`web/dist`), served by the API. None in development, where Vite serves it
    dist: Path | None = None
    # Jess's address, as the browser shows it: `https://<server>.<tailnet>.ts.net` on a server, from JESS_ADDRESS in
    # config/.env, which the installer writes. Passkeys are bound to it, and the API refuses a write from any other
    # origin (tech §1.9). None: the API doesn't start
    address: HttpUrl | None = None
    # A page that shows the address it is asked from, for the test of the home route (tech §5.5): either in a line `ip=…`,
    # or alone
    seen_at: HttpUrl = HttpUrl("https://www.cloudflare.com/cdn-cgi/trace")

    @field_validator("address")
    @classmethod
    def _an_origin(cls, address: HttpUrl | None) -> HttpUrl | None:
        # An origin only: a path, a query or a user would never match the browser's
        if address is not None and (address.path not in (None, "", "/") or address.query or address.username):
            msg = "web.address is an origin only, such as https://jess.example.ts.net"
            raise ValueError(msg)
        return address

    def origin(self) -> str:
        """The address as browsers send it in `Origin`: scheme, host and a port other than the scheme's own."""
        if self.address is None:
            msg = "Set Jess's address: web.address (WEB__ADDRESS), JESS_ADDRESS in config/.env on a server"
            raise RuntimeError(msg)
        return str(self.address).rstrip("/")


class DataSettings(Section):
    # The data folder (tech §1.13): `/srv/jess/data` in the image, where Compose mounts it: one git
    # repository (jess.data_repo), with the user's theme in its `theme/` (tech §1.19). None: no folder, and the theme's routes refuse every request
    root: Path | None = None


class AgentsSettings(Section):
    """Your other agents, each with its key (tech §1.20)."""

    # Of one key, by MCP and the API together: past it, it is told to wait
    requests_per_minute: int = Field(default=120, ge=1)
    # How long a request waits for Jess's answer, before it says that Jess is still working
    answer_within_seconds: float = Field(default=45, ge=0, le=300)


class CapturesSettings(Section):
    # The folder of the recordings and pictures you add, until they are read (tech §1.13): `/srv/jess/captures` in the
    # image. None: no folder, and Jess takes in text only
    root: Path | None = None


class SourcesSettings(Section):
    # The folder of the files you add, each named by its SHA-256 (tech §2.9): `/srv/jess/sources` in the image. None: no
    # folder, and Jess takes in no file but recordings and pictures
    root: Path | None = None
    # The largest file taken in. The API holds one whole while it comes
    max_file_mb: int = Field(default=64, ge=1, le=200)


class WorkspacesSettings(Section):
    """The files of the tasks' runs (tech §1.7). Past either limit, Jess asks you for more room."""

    # Their folder: `/srv/jess/workspaces` in the image. None: no folder, and no run works with code and files
    root: Path | None = None
    # A run holds one whole in memory, on both sides: never more than twice this, whatever you allow
    max_mb: int = Field(default=64, ge=1, le=128)
    max_total_mb: int = Field(default=2048, ge=1)


class ImportsSettings(Section):
    # The folder of what you brought to be imported, until 30 days after your last answer (tech §4.8):
    # `/srv/jess/imports` in the image. None: no folder, and Jess imports nothing
    root: Path | None = None


class BackupsSettings(Section):
    """The local backups' folders, in `backups/`, None as in development: Jess makes no backup; and the off-site copy (tech §2.8)."""

    # The data folder's nightly bundles, which the worker writes
    data: Path | None = None
    # The database's, which `backups` and PostgreSQL write: Jess only reads when the last one was
    database: Path | None = None
    # The files of your sources, which the worker copies there
    sources: Path | None = None
    # How often `secrets` copies what changed to your bucket: every hour, from 15 minutes to a day
    off_site_every_minutes: int = Field(default=60, ge=15, le=1440)


class SecretsSettings(Section):
    """The `secrets` container (tech §1.2). Without its address and credential, whatever needs a secret is refused."""

    url: HttpUrl | None = None
    # The file holding the credential Jess calls it with
    token_file: Path | None = None


class BrainSettings(Section):
    """The `brain` container (tech §6.2). Without its address, the brain is searched by the words in its files."""

    # GBrain, over MCP
    url: HttpUrl | None = None
    # The file holding the token both sides present: Jess to search, `brain` for its model's calls. None: no `brain`
    token_file: Path | None = None
    # Where Jess answers `brain`: its own address on their network alone. 0: a port the OS picks, as in tests
    relay_host: str = "127.0.0.1"
    relay_port: int = Field(default=8083, ge=0, le=65535)


class SandboxSettings(Section):
    """The `sandbox` container (tech §1.6). Without its address, no program is run."""

    # http://<name>:<port>, on the network Jess shares with it alone
    url: HttpUrl | None = None
    # The file holding the token Jess calls it with
    token_file: Path | None = None


class TracingSettings(Section):
    """Traces of the agents' runs, to an OpenTelemetry collector of yours (tech §4.7). Off unless it has an address."""

    # The collector's address for traces, such as http://collector:4318/v1/traces. It takes no key: a collector that
    # needs one to send further keeps it, never Jess (tech §1.18)
    endpoint: HttpUrl | None = None
    # Also what was said, to the model and by it, and the tools' arguments: private, so left out unless asked for
    include_content: bool = False


class JessSettings(Settings):
    database: DatabaseSettings
    api: ApiSettings = ApiSettings()
    admin: AdminSettings = AdminSettings()
    worker: WorkerSettings = WorkerSettings()
    web: WebSettings = WebSettings()
    data: DataSettings = DataSettings()
    agents: AgentsSettings = AgentsSettings()
    captures: CapturesSettings = CapturesSettings()
    sources: SourcesSettings = SourcesSettings()
    workspaces: WorkspacesSettings = WorkspacesSettings()
    imports: ImportsSettings = ImportsSettings()
    backups: BackupsSettings = BackupsSettings()
    secrets: SecretsSettings = SecretsSettings()
    brain: BrainSettings = BrainSettings()
    sandbox: SandboxSettings = SandboxSettings()
    tracing: TracingSettings = TracingSettings()


@cache
def get_settings() -> JessSettings:
    return JessSettings.load()
