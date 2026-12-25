"""The soul file (features §16b): short, since it is read in every conversation, and never saved over another save."""

from typing import Any
from uuid import uuid4

from httpx2 import AsyncClient, Response

from jess.db.agreement_models import SOUL_CAP
from tests.conftest import write_headers

SOUL = "/api/agreement/soul"


async def _save(api: AsyncClient, body: str, base: str | None) -> Response:
    return await api.put(SOUL, json={"body": body, "base_revision_id": base}, headers=write_headers())


async def _read(api: AsyncClient) -> dict[str, Any]:
    return (await api.get(SOUL)).json()


async def test_a_save_over_the_cap_is_refused_and_changes_nothing(api: AsyncClient) -> None:
    assert await _read(api) == {"body": "", "revision_id": None, "cap": SOUL_CAP}
    full = "é" * SOUL_CAP
    base = (await _save(api, full, None)).json()["value"]["revision_id"]

    refused = await _save(api, full + "é", base)

    assert refused.status_code == 422
    assert {name: refused.json()[name] for name in ("error", "length", "cap")} == {
        "error": "too_long",
        "length": SOUL_CAP + 1,
        "cap": SOUL_CAP,
    }
    assert await _read(api) == {"body": full, "revision_id": base, "cap": SOUL_CAP}


async def test_a_save_from_an_older_revision_is_refused_with_both(api: AsyncClient) -> None:
    await _save(api, "Be brief.", None)
    refused = await _save(api, "Be dry.", str(uuid4()))
    assert (refused.status_code, refused.json()["yours"], refused.json()["current"]["body"]) == (
        409,
        "Be dry.",
        "Be brief.",
    )
