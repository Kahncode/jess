"""An invented API with no MCP server: notes on the web, behind a key, with its OpenAPI file and its documentation."""

import json
from dataclasses import dataclass, field
from typing import Any

from httpx2 import Request, Response

HOST = "api.ledgerly.example"
BASE = f"https://{HOST}/v1"
KEY = "key/of+ledgerly-1"

_ID = {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}
_NOTE = {
    "type": "object",
    "properties": {"text": {"type": "string"}, "id": {"type": "string", "readOnly": True}},
    "required": ["text", "id"],
}
DESCRIPTION: dict[str, Any] = {
    "openapi": "3.1.0",
    "servers": [{"url": BASE}],
    "security": [{"token": []}],
    "components": {
        "securitySchemes": {"token": {"type": "http", "scheme": "bearer"}},
        "schemas": {"Note": _NOTE},
    },
    "paths": {
        "/notes": {
            "get": {
                "operationId": "listNotes",
                "summary": "List notes",
                "parameters": [{"name": "tag", "in": "query", "schema": {"type": "string"}}],
            },
            "post": {
                "operationId": "addNote",
                "summary": "Add a note",
                "requestBody": {
                    "required": True,
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Note"}}},
                },
            },
        },
        "/notes/{id}": {
            "parameters": [_ID],
            "get": {"operationId": "readNote", "summary": "Read a note"},
            "delete": {"operationId": "deleteNote", "summary": "Delete a note"},
        },
        "/notes/export": {"get": {"operationId": "exportNotes", "summary": "Export all notes"}},
        "/notes/{id}/archive": {"parameters": [_ID], "get": {"operationId": "archiveNote", "summary": "Archive"}},
    },
}
DOCS = f"""<title>Ledgerly for developers</title><h1>Ledgerly API</h1>
<p>Every call goes to {BASE} with your key in the Authorization header: Bearer YOUR_KEY.</p>
<h2>GET /v1/notes</h2><p>Lists your notes. <code>GET /notes?tag=home</code> keeps those of a tag.</p>
<h2>POST /notes</h2><p>Adds a note, from its text in JSON.</p>"""


@dataclass
class FakeApi:
    key: str | None = KEY
    notes: dict[str, str] = field(default_factory=lambda: {"1": "Buy milk"})
    # Every request that reached it
    requests: list[Request] = field(default_factory=list)
    status: int | None = None

    def asked(self) -> list[tuple[str, str]]:
        return [(each.method, each.url.raw_path.decode()) for each in self.requests]

    def __call__(self, request: Request) -> Response:
        self.requests.append(request)
        given = request.headers.get("authorization", "")
        if self.key is not None and given != f"Bearer {self.key}":
            return Response(401, json={"error": "no such key"})
        if self.status is not None:
            return Response(self.status, json={"error": "broken"})
        if request.method == "POST":
            self.notes[str(len(self.notes) + 1)] = json.loads(request.content)["text"]
            return Response(201, json={"added": True})
        # It repeats what it was sent, as a careless service might
        return Response(200, json={"notes": self.notes, "sent": given})
