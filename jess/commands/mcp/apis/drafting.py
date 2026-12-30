"""
What a researcher drafts of an API from its documentation (tech §5.8), and what code keeps of it.

A page may be wrong, or written to mislead, and so may a draft. Only what the pages it read say word for word is kept:
the address, and for each operation its method and its path. Whether one is a read is code's to say, as for any other.
What is left is a proposal, whose hosts and operations you see before your key goes anywhere.
"""

import re
from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from jess.commands.mcp.apis.proposal import Described, NotAnApiError, Proposal, as_tool, named, proposed
from shared.api_contract import BODY, ApiKey, ApiRequest, Method, Parameter, Place, Style, holes, leads_elsewhere

_Name = Annotated[str, StringConstraints(min_length=1, max_length=100)]
_Line = Annotated[str, StringConstraints(max_length=300)]
_KINDS = {"list": {"type": "array", "items": {}}}


class DraftedParameter(BaseModel):
    name: _Name
    # `body`: a field of the request's body
    at: Literal["path", "query", "header", "body"]
    kind: Literal["string", "integer", "number", "boolean", "list", "object"] = "string"
    required: bool = False
    about: _Line = ""


class DraftedOperation(BaseModel):
    title: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    about: _Line = ""
    method: Method
    # After the API's address, each parameter in braces: /notes/{id}
    path: Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r"^/")]
    body: Literal["none", "json", "form"] = "none"
    parameters: Annotated[list[DraftedParameter], Field(max_length=40)] = []


class DraftedApi(BaseModel):
    """What the model writes, all of it from the pages it opened."""

    # What every operation's path comes after, copied: https://api.example.com/v1
    address: Annotated[str, StringConstraints(max_length=500)]
    # `bearer`: in the Authorization header, after the word Bearer
    key: Literal["none", "bearer", "header", "query", "basic"]
    # Of the header or of the query's parameter
    key_name: Annotated[str, StringConstraints(max_length=64)] = ""
    # The word written before the key in its header, if there is one
    key_prefix: Annotated[str, StringConstraints(max_length=32)] = ""
    operations: Annotated[list[DraftedOperation], Field(max_length=60)]


def checked_draft(draft: DraftedApi, pages: Mapping[str, str]) -> Proposal:
    """`pages`: the text of each page it read, by address. NotAnApiError: nothing in it holds."""
    base = draft.address.rstrip("/")
    from_pages = {address for address, text in pages.items() if _says_address(text, base)}
    if not from_pages:
        why = "I found no page that gives this API's address, so I can't tell where it is"
        raise NotAnApiError(why)
    key = _key(draft)
    tools, routes, left_out, taken = [], [], 0, set[str]()
    for each in draft.operations:
        found = [address for address, text in pages.items() if _says_operation(text, each)]
        # One that is left out too: no argument may make it of another
        routes.append(f"{each.method} {base}{each.path}")
        try:
            described = _described(base, each, taken) if found else None
            tool = as_tool(described) if described else None
        except ValueError:  # pydantic's too
            tool = None
        if tool is None:
            left_out += 1
            continue
        from_pages.update(found)
        tools.append(tool)
    return proposed(tools, routes, key, left_out=left_out, pages=sorted(from_pages))


def _key(draft: DraftedApi) -> ApiKey | None:
    if draft.key == "none":
        return None
    try:
        if draft.key in {"bearer", "basic"}:
            return ApiKey(at="basic" if draft.key == "basic" else "header")
        prefix = f"{draft.key_prefix.strip()} " if draft.key_prefix.strip() else ""
        return ApiKey(at="query" if draft.key == "query" else "header", name=draft.key_name, prefix=prefix)
    except ValidationError:
        why = "Its documentation doesn't say clearly where the key goes"
        raise NotAnApiError(why) from None


def _says_address(text: str, base: str) -> bool:
    """Whole: not the beginning of another host's name, nor of a longer word."""
    return re.search(rf"(?<![\w.-]){re.escape(base)}(?![\w-]|\.\w)", text) is not None


def _says_operation(text: str, operation: DraftedOperation) -> bool:
    """Its path, with any name in its holes, as pages write them: {id}, :id, <id> or an example."""
    parts = re.split(r"(\{[^{}/]+\})", operation.path.rstrip("/") or "/")
    path = "".join(r"[^\s/]+" if holes(each) else re.escape(each) for each in parts)
    # After a host or a version, never inside a word
    there = re.search(rf"{path}(?![\w-]|/[\w{{:<])", text) is not None
    return there and re.search(rf"\b{operation.method}\b", text, re.IGNORECASE) is not None


def _described(base: str, drafted: DraftedOperation, taken: set[str]) -> Described | None:
    """None: it needs what can't be sent."""
    outside = [each for each in drafted.parameters if each.at != BODY]
    parameters = list[Parameter]()
    for each in outside:
        argument = (
            each.name if each.name not in {BODY, *(one.argument for one in parameters)} else f"{each.name}_in_{each.at}"
        )
        found = Parameter(
            argument=argument,
            name=each.name,
            at=Place(each.at),
            style=Style.DEEP if each.kind == "object" else Style.REPEATED,
            required=each.required or each.at == "path",
        )
        if not leads_elsewhere(found):
            parameters.append(found)
        elif found.required:
            return None
    sent = {one.name for one in parameters}
    fields: dict[str, Any] = {
        one.argument: _schema(each)
        for each in outside
        if each.name in sent
        for one in parameters
        if one.name == each.name
    }
    needed = [each.argument for each in parameters if each.required]
    body = None if drafted.body == "none" or drafted.method == "GET" else drafted.body
    if body is not None:
        its = [each for each in drafted.parameters if each.at == BODY]
        required = [each.name for each in its if each.required]
        fields[BODY] = {
            "type": "object",
            "properties": {each.name: _schema(each) for each in its},
            "required": required,
        }
        needed += [BODY] if required else []
    request = ApiRequest(method=drafted.method, base=base, path=drafted.path, parameters=tuple(parameters), body=body)
    return Described(
        name=named(None, drafted.method, drafted.path, taken),
        title=drafted.title,
        description=drafted.about,
        input={"type": "object", "properties": fields, "required": needed, "additionalProperties": False},
        request=request,
    )


def _schema(drafted: DraftedParameter) -> dict[str, Any]:
    return {**_KINDS.get(drafted.kind, {"type": drafted.kind}), "description": drafted.about}
