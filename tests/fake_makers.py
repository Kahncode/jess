"""An OpenAI and an Anthropic beyond `secrets`: a key, a list of one model, and a streamed answer."""

import json
from collections.abc import Sequence
from typing import Any

import httpx2

from shared.models_contract import Place
from tests.fake_openrouter import Reply, listed

# What each lists, and the same model in OpenRouter's public list. Of the other, nobody knows the price
NAMES = {Place.OPENAI: "cedar-2.1", Place.ANTHROPIC: "cedar-2-1-20260101"}
PRICED = [
    listed(f"{maker}/cedar-2.1", "0.000004", "0.00002", name="Maker: Cedar 2.1", context_length=200_000)
    | {"pricing": {"prompt": "0.000004", "completion": "0.00002", "input_cache_read": "0.000001"}}
    for maker in ("openai", "anthropic")
]
KEYS = {Place.OPENAI: "sk-proj-4d1c0a97b2e6", Place.ANTHROPIC: "sk-ant-9b2e4d1c0a97b2e6"}


def _events(*events: dict[str, Any]) -> list[bytes]:
    return [f"event: {each['type']}\ndata: {json.dumps(each)}\n\n".encode() for each in events]


def _of_openai(words: str) -> list[bytes]:
    whole: dict[str, Any] = {"id": "resp-1", "object": "response", "created_at": 1, "model": NAMES[Place.OPENAI]}
    whole |= {"output": [], "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}
    usage = {"input_tokens": 110, "output_tokens": 2, "total_tokens": 112}
    usage |= {"input_tokens_details": {"cached_tokens": 100}, "output_tokens_details": {"reasoning_tokens": 0}}
    part = {"type": "output_text", "text": "", "annotations": []}
    item = {"id": "msg-1", "type": "message", "role": "assistant", "status": "in_progress", "content": []}
    at = {"item_id": "msg-1", "output_index": 0, "content_index": 0}
    events = [
        {"type": "response.created", "response": whole | {"status": "in_progress"}},
        {"type": "response.output_item.added", "output_index": 0, "item": item},
        {"type": "response.content_part.added", **at, "part": part},
        {"type": "response.output_text.delta", **at, "delta": words, "logprobs": []},
        {"type": "response.completed", "response": whole | {"status": "completed", "usage": usage}},
    ]
    return _events(*(each | {"sequence_number": number} for number, each in enumerate(events)))


def _of_anthropic(words: str) -> list[bytes]:
    usage = {"input_tokens": 10, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 0, "output_tokens": 1}
    message = {"id": "msg-1", "type": "message", "role": "assistant", "model": NAMES[Place.ANTHROPIC], "content": []}
    return _events(
        {"type": "message_start", "message": message | {"stop_reason": None, "stop_sequence": None, "usage": usage}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": words}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 2}},
        {"type": "message_stop"},
    )


class FakeMaker:
    """Each answer is the next of `says`; an error's whole response is given as it is. The last stays."""

    def __init__(self, place: Place) -> None:
        self.place = place
        self.says: Sequence[str | httpx2.Response] = ["Good morning"]
        self.calls: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        key = request.headers.get("x-api-key") or request.headers["authorization"].removeprefix("Bearer ")
        if key != KEYS[self.place]:
            return httpx2.Response(401, json={"error": {"message": "No such key"}})
        if request.method == "GET":
            assert request.url.path == "/v1/models"
            return httpx2.Response(200, json={"data": [{"id": NAMES[self.place]}, {"id": "cedar-of-unknown-price"}]})
        self.calls.append(request)
        said, self.says = self.says[0], self.says[1:] or self.says
        if isinstance(said, httpx2.Response):
            return said
        parts = _of_openai(said) if self.place is Place.OPENAI else _of_anthropic(said)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=Reply(parts))
