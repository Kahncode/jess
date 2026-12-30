"""What Jess makes of an API's description (tech §5.8): its OpenAPI file, or what a researcher drafted from its pages."""

import json
from typing import Any

import pytest
import yaml

from jess.commands.mcp.apis.drafting import DraftedApi, DraftedOperation, DraftedParameter, checked_draft
from jess.commands.mcp.apis.openapi import read_openapi
from jess.commands.mcp.apis.proposal import LONGEST_OPERATION, NotAnApiError, Proposal
from tests.fake_api import BASE, DESCRIPTION, HOST

PAGE = f"Calls go to {BASE}. Use GET /notes/:id to read one, or POST /notes. DELETE needs care."


def _read(paths: dict[str, Any], address: str | None = None, **more: Any) -> Proposal:  # noqa: ANN401
    found = read_openapi(json.dumps(DESCRIPTION | {"paths": paths} | more), address)
    assert found is not None
    return found


@pytest.mark.parametrize("write", [json.dumps, yaml.safe_dump])
def test_a_file_becomes_typed_operations_and_only_a_plain_get_is_a_read(write: Any) -> None:  # noqa: ANN401
    found = read_openapi(write(DESCRIPTION), None)

    assert found is not None
    assert (found.hosts, found.key and found.key.at, found.left_out) == ([HOST], "header", 0)
    assert {each.name: each.pin.acts for each in found.tools} == {
        "addNote": True,
        "archiveNote": True,
        "deleteNote": True,
        "exportNotes": False,
        "listNotes": False,
        "readNote": False,
    }
    [add] = [each.pin for each in found.tools if each.name == "addNote"]
    assert add.input["required"] == ["body"]
    # The service fills in the id itself
    assert list(add.input["properties"]["body"]["properties"]) == ["text"]


def test_what_may_lead_elsewhere_or_cannot_be_sent_is_left_out() -> None:
    def get(**says: Any) -> dict[str, Any]:  # noqa: ANN401
        return {"get": says}

    needed = {"in": "header", "required": True, "schema": {}}
    found = _read(
        {
            "/fine": get(
                parameters=[{"name": "X-HTTP-Method-Override", "in": "header"}, {"name": "_method", "in": "query"}]
            ),
            "/override": get(parameters=[{"name": "X-HTTP-Method-Override", **needed}]),
            "/plain": get(servers=[{"url": "http://api.ledgerly.example"}]),
            "/inside": get(servers=[{"url": "https://10.0.0.1"}]),
            "/up/../admin": get(),
            "/hole/{id}": get(),
            "/upload": {"post": {"requestBody": {"required": True, "content": {"multipart/form-data": {}}}}},
        }
    )

    assert [each.pin.request and each.pin.request.route for each in found.tools] == [f"GET {BASE}/fine"]
    assert (found.tools[0].pin.input["properties"], found.left_out, found.hosts) == ({}, 6, [HOST])


def test_a_schema_that_holds_itself_or_grows_without_end_stays_short() -> None:
    grows = {
        "type": "object",
        "properties": {f"field_{each}": {"$ref": "#/components/schemas/G"} for each in range(30)},
    }
    body = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/G"}}}}
    components = DESCRIPTION["components"] | {"schemas": {"G": grows}}

    found = _read({"/deep": {"post": {"requestBody": body}}}, components=components)

    assert 0 < len(found.tools[0].pin.model_dump_json()) <= LONGEST_OPERATION


def test_its_address_may_be_relative_to_where_it_was_read() -> None:
    found = _read({"/notes": {"get": {}}}, "https://api.ledgerly.example/docs/openapi.json", servers=[{"url": "/v2"}])

    assert found.routes == [f"GET https://{HOST}/v2/notes"]


@pytest.mark.parametrize("changed", [{"swagger": "2.0"}, {"paths": {}}, {"servers": []}])
def test_a_file_that_cannot_be_used_says_why(changed: dict[str, Any]) -> None:
    with pytest.raises(NotAnApiError):
        read_openapi(json.dumps(DESCRIPTION | changed), None)


@pytest.mark.parametrize("text", ["<h1>Our API</h1>", '{"openapi": "3.1.0"}', "[1, 2]", "openapi: [", ""])
def test_anything_else_is_no_description(text: str) -> None:
    assert read_openapi(text, None) is None


def _draft(address: str, *operations: tuple[str, str]) -> DraftedApi:
    ids = [DraftedParameter(name="id", at="path")]
    made = [
        DraftedOperation.model_validate(
            {"title": "It", "method": method, "path": path, "parameters": ids if "{id}" in path else []}
        )
        for method, path in operations
    ]
    return DraftedApi(address=address, key="bearer", operations=made)


def test_only_what_a_page_says_word_for_word_is_kept_of_a_draft() -> None:
    draft = _draft(BASE, ("GET", "/notes/{id}"), ("POST", "/notes"), ("PUT", "/notes"), ("GET", "/users"))

    found = checked_draft(draft, {"https://docs.ledgerly.example": PAGE})

    assert sorted(found.routes) == [f"GET {BASE}/notes/{{id}}", f"POST {BASE}/notes"]
    assert (found.left_out, found.pages) == (2, ["https://docs.ledgerly.example"])


@pytest.mark.parametrize(
    "address", ["https://api.evil.example/v1", "https://api.ledgerly.exam", "https://ledgerly.example"]
)
def test_a_draft_of_an_address_no_page_gives_is_refused(address: str) -> None:
    with pytest.raises(NotAnApiError):
        checked_draft(_draft(address, ("POST", "/notes")), {"https://docs.ledgerly.example": PAGE})
