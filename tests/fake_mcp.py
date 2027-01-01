"""An MCP server on the web with its own sign-in, as a function of a request: stateful, and as strict as the standards."""

import base64
import hashlib
import json
import secrets
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

from httpx2 import Request, Response

HOST, SIGN_IN_HOST = "tools.example.com", "login.example.net"
ADDRESS = f"https://{HOST}/mcp"
ISSUER = f"https://{SIGN_IN_HOST}"
KEY = "key-of-the-service-1"
APP = {"client_id": "app-1", "client_secret": "app-secret-1"}

READ = {
    "name": "find_notes",
    "title": "Find notes",
    "description": "Find notes by their words.",
    "inputSchema": {"type": "object", "properties": {"words": {"type": "string"}}, "required": ["words"]},
    "annotations": {"readOnlyHint": True},
}
ACT = {
    "name": "add_note",
    "title": "Add a note",
    "description": "Add a note.",
    "inputSchema": {
        "type": "object",
        "properties": {"text": {"type": "string"}, "folder": {"type": "string"}},
        "required": ["text"],
    },
    "annotations": {"readOnlyHint": False, "destructiveHint": False},
}


@dataclass
class FakeMcp:
    # Who it lets in: anyone, a key, or a sign-in
    lets: str = "sign_in"
    registers: bool = True
    # How long an access token works
    seconds: int = 3600
    tools: dict[str, dict[str, Any]] = field(default_factory=lambda: {"find_notes": READ, "add_note": ACT})
    said: str = "Buy milk"
    # What one tool says instead, by its name; and what all of them do when they are asked too often
    answers: dict[str, str] = field(default_factory=dict)
    busy: str | None = None
    # Each call that reached a tool, as (name, arguments)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    # Every request, whichever host it was for
    requests: list[Request] = field(default_factory=list)
    clients: dict[str, str | None] = field(default_factory=lambda: {APP["client_id"]: APP["client_secret"]})
    codes: dict[str, dict[str, str]] = field(default_factory=dict)
    access: set[str] = field(default_factory=set)
    refresh: set[str] = field(default_factory=set)
    # The tools it lists and takes no call of
    refuses: set[str] = field(default_factory=set)
    # Where it sends every request of its tools, instead of answering
    redirects_to: str | None = None

    def __call__(self, request: Request) -> Response:
        self.requests.append(request)
        path = request.url.path
        if request.url.host == SIGN_IN_HOST:
            return self._sign_in(request, path)
        if request.url.host != HOST:
            return Response(404)
        if path == "/.well-known/oauth-protected-resource/mcp" and self.lets == "sign_in":
            about = {"resource": ADDRESS, "authorization_servers": [ISSUER], "scopes_supported": ["notes"]}
            return Response(200, json=about)
        return self._answer(request) if path == "/mcp" else Response(404)

    def consent(self, address: str) -> dict[str, str]:
        """You press Allow at the service: what its redirect brings back."""
        asked = {name: value for name, (value,) in parse_qs(urlsplit(address).query).items()}
        assert asked["client_id"] in self.clients
        assert (asked["resource"], asked["code_challenge_method"]) == (ADDRESS, "S256")
        code = secrets.token_urlsafe(8)
        self.codes[code] = asked
        return {"state": asked["state"], "code": code, "iss": ISSUER}

    def end_sign_in(self) -> None:
        self.access.clear()
        self.refresh.clear()

    def sent_to(self, host: str) -> list[Request]:
        return [each for each in self.requests if each.url.host == host]

    def _sign_in(self, request: Request, path: str) -> Response:
        if path == "/.well-known/oauth-authorization-server":
            return Response(200, json=self._metadata())
        if path == "/register" and self.registers:
            asked = json.loads(request.content)
            client_id = f"registered-{len(self.clients)}"
            self.clients[client_id] = None
            return Response(201, json={"client_id": client_id, "redirect_uris": asked["redirect_uris"]})
        return self._token(request) if path == "/token" else Response(403, json={"error": "access_denied"})

    def _metadata(self) -> dict[str, Any]:
        return {
            "issuer": ISSUER,
            "authorization_endpoint": f"{ISSUER}/authorize",
            "token_endpoint": f"{ISSUER}/token",
            "registration_endpoint": f"{ISSUER}/register",
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "authorization_response_iss_parameter_supported": True,
        }

    def _token(self, request: Request) -> Response:
        form = {name: value for name, (value,) in parse_qs(request.content.decode()).items()}
        if self.clients.get(form["client_id"], "unknown") != form.get("client_secret"):
            return Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "refresh_token":
            good = form["refresh_token"] in self.refresh
            # Each works once
            self.refresh.discard(form["refresh_token"])
        else:
            asked = self.codes.pop(form["code"], {})
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            its = (asked.get("code_challenge"), asked.get("redirect_uri"), asked.get("client_id"))
            good = its == (challenge, form["redirect_uri"], form["client_id"])
        if not good or form["resource"] != ADDRESS:
            return Response(400, json={"error": "invalid_grant"})
        access, refresh = f"access-{secrets.token_urlsafe(8)}", f"refresh-{secrets.token_urlsafe(8)}"
        self.access.add(access)
        self.refresh.add(refresh)
        answer = {"access_token": access, "refresh_token": refresh, "token_type": "Bearer", "expires_in": self.seconds}
        return Response(200, json=answer)

    def _lets_in(self, request: Request) -> bool:
        given = request.headers.get("authorization", "").removeprefix("Bearer ")
        return self.lets == "anyone" or given in (self.access if self.lets == "sign_in" else {KEY})

    def _answer(self, request: Request) -> Response:
        if not self._lets_in(request):
            return Response(401, headers={"WWW-Authenticate": "Bearer"})
        if self.redirects_to is not None:
            return Response(307, headers={"Location": self.redirects_to})
        if request.method != "POST":
            return Response(405)
        message = json.loads(request.content)
        if "id" not in message:
            return Response(202)
        return Response(200, json={"jsonrpc": "2.0", "id": message["id"], **self._result(message, request)})

    def _result(self, message: dict[str, Any], request: Request) -> dict[str, Any]:
        asked = message.get("params", {})
        match message["method"]:
            case "initialize":
                server = {"name": "notes", "version": "1"}
                version = asked["protocolVersion"]
                return {"result": {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": server}}
            case "tools/list":
                return {"result": {"tools": list(self.tools.values())}}
            case "tools/call" if asked["name"] in self.tools.keys() - self.refuses:
                self.calls.append((asked["name"], asked.get("arguments", {})))
                if self.busy is not None:
                    return {"result": {"content": [{"type": "text", "text": self.busy}], "isError": True}}
                if (said := self.answers.get(asked["name"])) is not None:
                    return {"result": {"content": [{"type": "text", "text": said}], "isError": False}}
                # It repeats what it was sent, as a careless server might
                text = f"{self.said} ({request.headers.get('authorization', '')})"
                return {"result": {"content": [{"type": "text", "text": text}], "isError": False}}
        return {"error": {"code": -32601, "message": "Method not found"}}
