"""Where everything is in the container (deploy/compose.yaml)."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Places:
    # The data repository, mounted read-only
    data: Path = Path("/srv/jess/data")
    # GBrain's database and what it was built with
    index: Path = Path("/srv/jess/index")
    # In memory: GBrain's home, which it may write to
    home: Path = Path("/tmp/gbrain")  # noqa: S108 - the container's own
    token_file: Path = Path("/run/secrets/brain_token")
    jess: str = "http://embeddings:8083"
    # Where `jess` asks, and where GBrain listens, in the container alone
    door_host: str = "0.0.0.0"  # noqa: S104 - on the `brain` network, which only `jess` shares
    door_port: int = 8084
    gbrain_port: int = 3131
    command: tuple[str, ...] = ("bun", "/opt/gbrain/src/cli.ts")

    @property
    def pages(self) -> Path:
        return self.data / "brain"

    @property
    def gbrain(self) -> str:
        return f"http://127.0.0.1:{self.gbrain_port}"

    def token(self) -> str:
        return self.token_file.read_text(encoding="utf-8").strip()
