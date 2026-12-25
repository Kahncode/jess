"""
A request `jess` has the broker of the `secrets` container send with a secret (tech §1.5), and the lease of its run.

`secrets` refuses it once the run's lease expired, or `jess` said the run was stopped, and refuses an effect nothing allows
(`shared.effect_contract`).
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Base64Bytes, Field, StringConstraints

from shared.effect_contract import Claim
from shared.secrets_contract import Connection, Data

# The `error` code of a request for a run whose token isn't current
RUN_REVOKED = "run_revoked"
FenceToken = Annotated[int, Field(ge=1)]


class RunLease(Data):
    """The run a request is for, with its fence token and when its lease ends (tech §1.5)."""

    run: UUID
    token: FenceToken
    expires_at: AwareDatetime


class RevokeRun(Data):
    """The run was stopped: `secrets` can't read the database, so `jess` tells it. This token and older ones are void."""

    run: UUID
    token: FenceToken


class ForwardRequest(Data):
    """A request the broker sends for a connection, with its secret in one header: `<prefix><value>`."""

    user: UUID
    connection: Connection
    secret_id: UUID
    # The run it is for, None outside one. Refused once its lease expired or was revoked
    run: RunLease | None = None
    # The effect it makes, None for a read. Refused when neither a grant nor a rule allows it
    effect: Claim | None = None
    method: Literal["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
    url: Annotated[str, StringConstraints(max_length=8192)]
    headers: dict[str, str] = Field(default_factory=dict)
    body: Base64Bytes = b""
    secret_header: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,64}$")] = "Authorization"  # noqa: S105 - a header
    secret_prefix: Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{0,32}$")] = "Bearer "  # noqa: S105


class ForwardResponse(Data):
    status: int
    headers: list[tuple[str, str]]
    body: Base64Bytes
