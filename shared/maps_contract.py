"""The Google Maps key, as `jess` and `secrets` speak of it (tech §5.1): its connection, its hosts, and its test."""

from enum import StrEnum
from typing import Annotated

from pydantic import StringConstraints

from shared.secrets_contract import Data

# No connected account's: those are named `google:<id>`
MAPS_CONNECTION = "google-maps"
PLACES_HOST = "places.googleapis.com"
ROUTES_HOST = "routes.googleapis.com"
# The only header it goes in, with nothing before it
KEY_HEADER = "X-Goog-Api-Key"


class MapsProblem(StrEnum):
    """What the setup's test found missing. The app's guide names the step that fixes each (tech §5.6)."""

    NO_ANSWER = "no_answer"
    WRONG_KEY = "wrong_key"
    NO_BILLING = "no_billing"
    PLACES_OFF = "places_off"
    ROUTES_OFF = "routes_off"
    # The key's own restrictions leave out what Jess asks, or the server it asks from
    KEY_LIMITED = "key_limited"


class MapsKeyTest(Data):
    """One request to each API, None once it passed. A key that passed both is saved, and no other."""

    places: MapsProblem | None
    routes: MapsProblem | None
    # The number of the key's project at Google, when a refusal named it: for a link to the right page
    project: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,30}$")] | None = None

    @property
    def passed(self) -> bool:
        return self.places is None and self.routes is None
