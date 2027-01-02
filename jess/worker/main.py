"""
The worker: procrastinate's worker on Jess's jobs, in one process with the tick and six loops.

One claims the wakes that come due; one records what happened to the secrets of the vault; one queues the sync of the
calendars; one has the outside heartbeat say that Jess is running; one looks after the imports; one turns the nightly
backups on, then ends. At its start, it puts back the files of sources that a restore left missing.
"""

import asyncio
import contextlib

from procrastinate import PsycopgConnector

import jess.agents.describing_apis
import jess.agents.task_research
import jess.agents.task_work
import jess.chat.cards
import jess.chat.work  # noqa: F401 - its job
from jess.agents.tracing import start_tracing, stop_tracing
from jess.commands.effects.uncertain import settle_at_start
from jess.commands.runs.starting import Restart
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database, libpq_url
from jess.jobs.queue import DATABASE_CONTEXT_KEY, job_app, job_manager
from jess.settings import JessSettings
from jess.worker.calendars import watch_calendars
from jess.worker.first_backup import turn_on_backups
from jess.worker.heartbeat import keep_heartbeat
from jess.worker.imports import watch_imports
from jess.worker.secret_events import watch_secret_events
from jess.worker.sources import bring_files_back
from jess.worker.tick import WORKER_NAME, tick_forever
from jess.worker.wakes import claim_pass, utc_now, watch_wakes
from shared.core.logging import get_logger

# procrastinate's own connections beside the jobs': one to listen for new jobs, one for its heartbeat, and one that
# holds the update pause's gate while a job is fetched (jess.jobs.queue)
_PROCRASTINATE_CONNECTIONS = 3


async def run_worker(settings: JessSettings, *, wait: bool = True, install_signal_handlers: bool = True) -> None:
    """
    Run the jobs until a stop signal (SIGINT, SIGTERM), then let the running ones finish.

    With `wait=False`, claim the wakes already due, run the jobs already due and return: used by tests.
    """
    worker = settings.worker
    tracing = start_tracing(settings.tracing)
    database = Database(settings.database, settings.data.root)
    # A connector of its own for each run: procrastinate keeps a pool it was given open after the run, closed
    connector = PsycopgConnector(
        conninfo=libpq_url(settings.database.app_url()),
        min_size=1,
        max_size=worker.concurrency + _PROCRASTINATE_CONNECTIONS,
    )
    job_manager.agent_runs_at_once = worker.agent_runs_at_once
    restart = Restart.of(worker, up_since=utc_now())
    tick = asyncio.create_task(tick_forever(database, worker.tick_interval_seconds, worker.heartbeat_path))
    background = [tick]
    secrets = database.through = SecretsClient(settings.secrets)
    if wait and settings.secrets.url is not None:
        background.append(asyncio.create_task(watch_secret_events(database, secrets)))
        background.append(asyncio.create_task(watch_calendars(database)))
        background.append(asyncio.create_task(keep_heartbeat(database, secrets, worker.stale_after_seconds)))
    if wait and settings.backups.data is not None:
        background.append(asyncio.create_task(turn_on_backups(database)))
    if wait and settings.backups.sources is not None:
        background.append(asyncio.create_task(bring_files_back(database)))
    if wait and settings.imports.root is not None:
        background.append(asyncio.create_task(watch_imports(database)))
    if wait:
        background.append(asyncio.create_task(watch_wakes(database, libpq_url(settings.database.app_url()), restart)))
    try:
        if wait:
            background.append(asyncio.create_task(settle_at_start(database, "worker")))
        else:
            await settle_at_start(database, "worker")
            await claim_pass(database, utc_now(), restart)
        with job_app.replace_connector(connector):
            async with job_app.open_async():
                get_logger().info("[Startup] Worker started.", concurrency=worker.concurrency)
                await job_app.run_worker_async(
                    name=WORKER_NAME,
                    concurrency=worker.concurrency,
                    wait=wait,
                    install_signal_handlers=install_signal_handlers,
                    additional_context={DATABASE_CONTEXT_KEY: database},
                )
    finally:
        for task in background:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await secrets.close()
        await database.close()
        stop_tracing(tracing)
