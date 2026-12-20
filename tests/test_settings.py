"""Settings: read with their defaults, and changed by giving only what changes."""

from httpx2 import AsyncClient

from tests.conftest import write_headers


async def test_a_change_keeps_the_settings_it_does_not_give(api: AsyncClient) -> None:
    defaults = (await api.get("/api/settings")).json()
    first = {"home_time_zone": "Europe/Paris", "shortcuts": {"items.new": "n"}}
    await api.patch("/api/settings", json=first, headers=write_headers())

    changed = await api.patch("/api/settings", json={"theme_enabled": True}, headers=write_headers())

    assert changed.status_code == 200
    assert (await api.get("/api/settings")).json() == defaults | first | {"theme_enabled": True}
    assert defaults["theme_enabled"] is False


async def test_settings_are_checked(api: AsyncClient) -> None:
    invalid = [{"home_time_zone": "Mars/Olympus"}, {"update_mode": "never"}, {"shortcuts": {"a": "k", "b": "k"}}]
    responses = [await api.patch("/api/settings", json=body, headers=write_headers()) for body in invalid]
    assert [response.status_code for response in responses] == [422, 422, 422]
