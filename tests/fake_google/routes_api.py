"""The Routes API of the fake Google: how long a trip takes by each mode, refusing what Google refuses."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any


def _usual() -> dict[str, int | None]:
    return {"BICYCLE": 900, "TRANSIT": 1500, "DRIVE": 600, "WALK": 2400}


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class FakeRoutes:
    # Seconds on the way by each mode, None where there is no route
    lasts: dict[str, int | None] = field(default_factory=_usual)
    # By public transport: seconds from the time asked for to the ride's start, or from its end to it, None when all is on
    # foot. A walk of 2 minutes comes before the ride, and one of 3 after it
    waits: int | None = None
    # What was asked, in order
    asked: list[dict[str, Any]] = field(default_factory=list)
    # A test with a time of its own gives it here, or its trips are in Google's past once that day comes
    clock: Callable[[], datetime] = _utc_now

    def answer(self, body: dict[str, Any], fields: str) -> dict[str, Any] | None:
        """None: refused."""
        self.asked.append(body)
        mode = body.get("travelMode", "DRIVE")
        if _refuses(body, mode, self.clock()):
            return None
        lasts = self.lasts[mode]
        if lasts is None:
            return {}
        route: dict[str, Any] = {"duration": f"{lasts}s"}
        if mode == "TRANSIT" and self.waits is not None and "routes.legs.steps" in fields:
            route["legs"] = [{"steps": self._steps(body, lasts, self.waits)}]
        return {"routes": [route]}

    def _steps(self, body: dict[str, Any], lasts: int, waits: int) -> list[dict[str, Any]]:
        before, after = 120, 180
        ride = timedelta(seconds=lasts - before - after)
        if "arrivalTime" in body:
            end = datetime.fromisoformat(body["arrivalTime"]) - timedelta(seconds=waits + after)
            start = end - ride
        else:
            start = datetime.fromisoformat(body["departureTime"]) + timedelta(seconds=waits + before)
            end = start + ride
        stops = {"departureTime": start.isoformat(), "arrivalTime": end.isoformat()}
        riding = {"staticDuration": f"{ride.total_seconds():.0f}s", "transitDetails": {"stopDetails": stops}}
        return [{"staticDuration": f"{before}s"}, riding, {"staticDuration": f"{after}s"}]


def _refuses(body: dict[str, Any], mode: str, now: datetime) -> bool:
    times = [datetime.fromisoformat(body[name]) for name in ("departureTime", "arrivalTime") if name in body]
    if "routingPreference" in body and mode != "DRIVE":
        return True
    if mode != "TRANSIT":
        return "departureTime" in body and times[0] < now
    known = all(now - timedelta(days=7) <= each <= now + timedelta(days=100) for each in times)
    return len(times) > 1 or not known
