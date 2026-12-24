"""
What `jess` and the `secrets` container say to each other about the outside heartbeat (tech §1.15), typed once for both.

The two addresses are settings, shown again in Settings, Backups (D82). `secrets` keeps them: a request for a ping never
names one.
"""

from enum import StrEnum

from pydantic import AwareDatetime

from shared.secrets_contract import Data, KeyText


class Sign(StrEnum):
    """What the heartbeat service is told, each at an address of its own."""

    # "I am running": the worker's checks pass
    ALIVE = "alive"
    # "Backups reach the bucket": an off-site copy worked
    BACKUPS = "backups"


class Heartbeat(Data):
    """The address of each sign's check."""

    alive: KeyText
    backups: KeyText


class PingProblem(StrEnum):
    """What the setup's test ping found wrong with an address. The app's guide names the step that fixes each."""

    NO_ANSWER = "no_answer"
    # The service answers, but no check of its has this address
    NO_CHECK = "no_check"
    # Both signs on one check: it would stay quiet while either goes on
    SAME = "same"


class HeartbeatTest(Data):
    """The test ping to each address, None once it arrived. They are saved once both did, and never otherwise."""

    alive: PingProblem | None
    backups: PingProblem | None

    @property
    def passed(self) -> bool:
        return self.alive is None and self.backups is None


class HeartbeatView(Data):
    """Where each sign goes, and when it last arrived."""

    addresses: Heartbeat
    alive_at: AwareDatetime | None
    backups_at: AwareDatetime | None
