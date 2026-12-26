"""One typed answer of the `classifier` role on an effect, in time or not at all: it can only make Jess ask you."""

import asyncio
from collections.abc import Awaitable
from uuid import UUID

from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModelSettings

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.secrets.client import SecretsClient
from jess.db.fencing import RunStoppedError
from jess.jobs import Work
from jess.settings import get_settings
from shared.core.logging import get_logger

SETTINGS = OpenRouterModelSettings(max_tokens=200, openrouter_reasoning={"effort": "none"})


async def in_time[T](answer: Awaitable[T], seconds: float, check: str) -> T | None:
    """None: whatever stopped it, you are asked. Only the run's own stop goes through. `check`: its name, for the log."""
    try:
        async with asyncio.timeout(seconds):
            return await answer
    except RunStoppedError:
        raise
    except (CommandError, TimeoutError) as error:
        get_logger().warning(f"{check} gave no answer", error=type(error).__name__)
    except Exception as error:  # noqa: BLE001 - whatever stopped it, you are asked
        get_logger().error(f"{check} failed", exc_info=error)
    return None


async def classifier(work: Work, client: SecretsClient, space_id: UUID, run_id: UUID | None) -> tuple[Model, str]:
    """The model, for the run whose `work` and `client` these are, and the assistant's name for its prompt."""
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - `jess.ai` uses the commands

    if work.user_id is None:
        msg = "An effect is someone's"
        raise RuntimeError(msg)
    async with work.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
    purpose = Purpose(Role.CLASSIFIER, space_id=space_id, run_id=run_id)
    return await ModelCalls(work.database, client).model(work.user_id, purpose), name
