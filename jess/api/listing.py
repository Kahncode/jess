"""
`python -m jess routes`: the API's routes under /api, as JSON, for `jess doctor --security` on the host.

The doctor calls each route not declared `@public` without a session, and fails when one answers anything but 401; it
also fails on a public route it doesn't expect (tech §1.18).
"""

import json
from typing import TextIO

from fastapi import FastAPI
from fastapi.routing import iter_route_contexts

from jess.api.guard import is_public
from jess.api.main import add_routes
from jess.api.web_app import is_api


def api_routes() -> list[dict[str, str | bool]]:
    """`{"method", "path", "public"}` for each method of each route under /api, sorted."""
    app = FastAPI()
    add_routes(app)
    return sorted(
        (
            {"method": method, "path": route.path, "public": is_public(route.endpoint)}
            for route in iter_route_contexts(app.router.routes)
            if route.endpoint is not None and route.path is not None and is_api(route.path)
            for method in route.methods or ()
        ),
        key=lambda route: (str(route["path"]), str(route["method"])),
    )


def print_routes(out: TextIO) -> int:
    out.write(json.dumps(api_routes()) + "\n")
    return 0
