import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import cache

from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware
from starlette.responses import JSONResponse

from jess.agents.tracing import start_tracing, stop_tracing
from jess.api.access import router as access_router
from jess.api.activity import router as activity_router
from jess.api.admin import serve_admin_api
from jess.api.agent_guard import AgentGuard
from jess.api.agent_items import router as agent_items_router
from jess.api.agent_limit import AgentLimit
from jess.api.agent_mcp import router as agent_mcp_router
from jess.api.agents import router as agents_router
from jess.api.agreement import router as agreement_router
from jess.api.automations import router as automations_router
from jess.api.backups import router as backups_router
from jess.api.brain import router as brain_router
from jess.api.brain_relay import serve_brain_relay
from jess.api.calendar import router as calendar_router
from jess.api.capture_review import router as capture_review_router
from jess.api.captures import router as captures_router
from jess.api.chats import router as chats_router
from jess.api.connections import router as connections_router
from jess.api.costs import router as costs_router
from jess.api.day import router as day_router
from jess.api.decisions import router as decisions_router
from jess.api.errors import command_refused
from jess.api.events import router as events_router
from jess.api.goals import router as goals_router
from jess.api.goals_reviews import router as goals_reviews_router
from jess.api.going_back import router as going_back_router
from jess.api.guard import ApiGuard
from jess.api.health import router as health_router
from jess.api.home_route import router as home_route_router
from jess.api.import_parts import router as import_parts_router
from jess.api.imports import router as imports_router
from jess.api.items import router as items_router
from jess.api.kept_views import router as kept_views_router
from jess.api.labels import router as labels_router
from jess.api.library_drafts import router as library_drafts_router
from jess.api.library_scripts import router as library_scripts_router
from jess.api.library_services import router as library_services_router
from jess.api.mail import router as mail_router
from jess.api.manifest import router as manifest_router
from jess.api.mcp import router as mcp_router
from jess.api.mcp_apis import router as mcp_apis_router
from jess.api.mcp_found import router as mcp_found_router
from jess.api.mcp_local import router as mcp_local_router
from jess.api.models import router as models_router
from jess.api.notifications import router as notifications_router
from jess.api.oauth import router as oauth_router
from jess.api.objectives import router as objectives_router
from jess.api.onboarding import router as onboarding_router
from jess.api.people import router as people_router
from jess.api.places import router as places_router
from jess.api.plan import router as plan_router
from jess.api.project_files import router as project_files_router
from jess.api.push import router as push_router
from jess.api.reading import router as reading_router
from jess.api.recovery_kit import router as recovery_kit_router
from jess.api.reminders import router as reminders_router
from jess.api.reviews import router as reviews_router
from jess.api.routines import router as routines_router
from jess.api.run_events import router as run_events_router
from jess.api.runs import router as runs_router
from jess.api.scheduling import router as scheduling_router
from jess.api.secrets import router as secrets_router
from jess.api.send_list import router as send_list_router
from jess.api.series import router as series_router
from jess.api.skills import router as skills_router
from jess.api.slow_burn import router as slow_burn_router
from jess.api.sources import router as sources_router
from jess.api.spaces import router as spaces_router
from jess.api.theme import router as theme_router
from jess.api.time_off import router as time_off_router
from jess.api.travel import router as travel_router
from jess.api.trips import router as trips_router
from jess.api.trust import router as trust_router
from jess.api.updates import router as updates_router
from jess.api.user_settings import router as settings_router
from jess.api.web_app import API_PREFIX, serve_web_app
from jess.api.writing import router as writing_router
from jess.chat.turns import Turns
from jess.commands import CommandError
from jess.commands.brain.index import BrainIndex
from jess.commands.effects.uncertain import settle_at_start
from jess.commands.places.memory import PlaceMemory
from jess.commands.secrets.client import SecretsClient
from jess.data_repo import DataRepo
from jess.db.database import Database
from jess.db.pause import JessIsUpdatingError
from jess.settings import JessSettings, get_settings
from shared.core.catch_exception_middleware import CatchExceptionMiddleware
from shared.core.logging import RequestIDLoggerMiddleware, configure_logging, get_logger
from shared.core.request_context import RequestContextMiddleware

# How long a client waits before it tries a refused write again
_UPDATING_RETRY_AFTER_SECONDS = 60


def _updating_response() -> JSONResponse:
    """A write refused during an update (tech §1.10): the app shows "updating, back shortly"."""
    return JSONResponse(
        {"error": "updating", "detail": "I'm updating, back shortly."},
        status_code=503,
        headers={"Retry-After": str(_UPDATING_RETRY_AFTER_SECONDS)},
    )


async def _updating(_request: Request, _error: Exception) -> JSONResponse:
    return _updating_response()


@cache
def _all_routes() -> APIRouter:
    """
    Every route, made once per process: nothing in them belongs to one app.

    FastAPI builds an included router's routes at its first request, which takes about half a second for all of Jess's:
    each of the tests' apps would do it again.
    """
    every = APIRouter()
    every.include_router(health_router)
    # A provider sends the browser there, without its session: its one-time state is what is checked
    every.include_router(oauth_router)
    # Another agent of yours, with its key
    every.include_router(agent_mcp_router)
    # Under /api, behind the guard (jess.api.guard)
    routers = (
        access_router,
        spaces_router,
        settings_router,
        activity_router,
        agents_router,
        events_router,
        captures_router,
        sources_router,
        capture_review_router,
        items_router,
        home_route_router,
        import_parts_router,
        imports_router,
        kept_views_router,
        labels_router,
        library_drafts_router,
        library_scripts_router,
        library_services_router,
        skills_router,
        decisions_router,
        onboarding_router,
        theme_router,
        manifest_router,
        updates_router,
        series_router,
        reminders_router,
        notifications_router,
        objectives_router,
        goals_router,
        slow_burn_router,
        automations_router,
        routines_router,
        goals_reviews_router,
        reviews_router,
        send_list_router,
        runs_router,
        run_events_router,
        chats_router,
        secrets_router,
        models_router,
        reading_router,
        costs_router,
        agreement_router,
        writing_router,
        brain_router,
        connections_router,
        mail_router,
        mcp_router,
        mcp_apis_router,
        mcp_found_router,
        mcp_local_router,
        people_router,
        places_router,
        plan_router,
        project_files_router,
        push_router,
        scheduling_router,
        travel_router,
        trips_router,
        trust_router,
        calendar_router,
        day_router,
        time_off_router,
        backups_router,
        going_back_router,
        recovery_kit_router,
    )
    for router in routers:
        every.include_router(router, prefix=API_PREFIX)
    # Documented apart, for whoever writes to them with a key: `GET /api/agent/openapi.json`
    every.include_router(agent_items_router, prefix=API_PREFIX, include_in_schema=False)
    return every


def add_routes(app: FastAPI) -> None:
    """Every route of the API. `python -m jess routes` lists those under /api from here (`jess.api.listing`)."""
    # A refused command answers its own status
    app.add_exception_handler(CommandError, command_refused)
    app.router.routes.extend(_all_routes().routes)


def create_app(settings: JessSettings | None = None) -> FastAPI:
    """The API. uvicorn calls it with no settings (`--factory`): they load from the config file then."""
    start_time = time.perf_counter()
    settings = settings or get_settings()
    configure_logging(settings)
    database = Database(settings.database, settings.data.root)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.data.root:
            await asyncio.to_thread(DataRepo(settings.data.root).create)
        # The admin API, beside the app on a port of its own (jess.api.admin)
        # and what `brain` may ask (jess.api.brain_relay)
        async with (
            serve_admin_api(settings, database) as admin_address,
            serve_brain_relay(settings, database, app.state.secrets),
        ):
            app.state.admin_address = admin_address
            tracing = start_tracing(settings.tracing)
            recovering = asyncio.gather(
                app.state.turns.recover_when_possible(), settle_at_start(database, "api"), return_exceptions=True
            )
            yield
        recovering.cancel()
        await app.state.turns.close()
        stop_tracing(tracing)
        await app.state.brain_index.close()
        await app.state.secrets.close()
        await database.close()

    dev = settings.is_dev_environment()
    # The API docs and schema only in development: the TypeScript client is generated from them there
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if dev else None,
        redoc_url="/redoc" if dev else None,
        openapi_url="/openapi.json" if dev else None,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.secrets = database.through = SecretsClient(settings.secrets)
    app.state.agent_limit = AgentLimit(settings.agents.requests_per_minute)
    app.state.brain_index = BrainIndex(settings.brain)
    app.state.places = PlaceMemory()
    app.state.turns = Turns(database, app.state.secrets, settings.data.root)
    # Wherever a request writes, during an update (jess.db.pause)
    app.add_exception_handler(JessIsUpdatingError, _updating)

    # Middlewares, from innermost to outermost. The guard: sign-in, CSRF and idempotency keys under /api
    app.add_middleware(ApiGuard, origin=settings.web.origin(), updating=_updating_response)
    app.add_middleware(AgentGuard, origin=settings.web.origin(), updating=_updating_response)
    app.add_middleware(CatchExceptionMiddleware, show_errors=dev)
    app.add_middleware(RequestIDLoggerMiddleware)
    app.add_middleware(RequestContextMiddleware)
    if settings.allowed_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*settings.allowed_hosts, "localhost", "127.0.0.1"])
    if settings.redirect_https:
        app.add_middleware(HTTPSRedirectMiddleware)

    add_routes(app)
    # Last: the app answers only what no route does
    if settings.web.dist:
        serve_web_app(app, settings.web.dist)

    get_logger().info(
        "[Startup] API started.",
        environment=settings.app_environment.value,
        startup_time_ms=int((time.perf_counter() - start_time) * 1000),
    )
    return app
