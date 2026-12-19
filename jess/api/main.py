import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware

from jess.api.health import router as health_router
from jess.api.web_app import serve_web_app
from jess.db.database import Database
from jess.settings import JessSettings, get_settings
from shared.core.catch_exception_middleware import CatchExceptionMiddleware
from shared.core.logging import RequestIDLoggerMiddleware, configure_logging, get_logger
from shared.core.request_context import RequestContextMiddleware


def create_app(settings: JessSettings | None = None) -> FastAPI:
    """The API. uvicorn calls it with no settings (`--factory`): they load from the config file then."""
    start_time = time.perf_counter()
    settings = settings or get_settings()
    configure_logging(settings)
    database = Database(settings.database)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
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

    # Middlewares, from innermost to outermost
    app.add_middleware(CatchExceptionMiddleware, show_errors=dev)
    app.add_middleware(RequestIDLoggerMiddleware)
    app.add_middleware(RequestContextMiddleware)
    if settings.allowed_hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*settings.allowed_hosts, "localhost", "127.0.0.1"])
    if settings.redirect_https:
        app.add_middleware(HTTPSRedirectMiddleware)

    app.include_router(health_router)
    # Last: the app answers only what no route does
    if settings.web.dist:
        serve_web_app(app, settings.web.dist)

    get_logger().info(
        "[Startup] API started.",
        environment=settings.app_environment.value,
        startup_time_ms=int((time.perf_counter() - start_time) * 1000),
    )
    return app
