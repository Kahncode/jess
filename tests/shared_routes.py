"""The API's routes, worked out once for every app of a run (`routes_worked_out_once` in `tests/conftest.py`)."""

from collections.abc import Callable

from fastapi import FastAPI

from jess.api import main


def shared_routes() -> Callable[[FastAPI], None]:
    """What stands for `main.add_routes`: it gives an app the routes of a first one."""
    first = FastAPI()
    main.add_routes(first)
    # Without the first app's own, such as /docs
    own = len(FastAPI().router.routes)

    def add_routes(app: FastAPI) -> None:
        app.router.routes.extend(first.router.routes[own:])
        app.exception_handlers.update(first.exception_handlers)

    return add_routes
