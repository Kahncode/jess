"""Google Maps' places, from the Places API (New). Each request asks only for the fields read here: Google bills by them."""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from jess.providers.contacts import ADDRESS_LENGTH, CONTACT_NAME_LENGTH
from jess.providers.google.contacts import one_line
from jess.providers.google.maps import read_maps
from jess.providers.link import Answer, Link
from jess.providers.places import FoundPlace, Position, Suggestion
from jess.providers.problems import UnreachableError

_PLACES = "https://places.googleapis.com/v1/places"
_PREDICTION = "suggestions.placePrediction"
_SUGGESTED = ",".join(
    f"{_PREDICTION}.{name}"
    for name in (
        "placeId",
        "structuredFormat.mainText.text",
        "structuredFormat.secondaryText.text",
        "types",
        "distanceMeters",
    )
)
_NEAR_METERS = 50_000.0
# Of every place, or of a plain address: they say nothing of what it is
_NOT_KINDS = frozenset(
    {"establishment", "point_of_interest", "geocode", "premise", "subpremise", "street_address", "route", "political"}
)


class _Text(BaseModel):
    text: str = ""


class _Format(BaseModel):
    main: _Text = Field(alias="mainText")
    secondary: _Text = Field(default=_Text(), alias="secondaryText")


class _Prediction(BaseModel):
    place_id: str = Field(alias="placeId", pattern=r"^[A-Za-z0-9_-]{1,1024}$")
    format: _Format = Field(alias="structuredFormat")
    types: list[str] = []
    meters: int | None = Field(default=None, alias="distanceMeters")


class _Suggested(BaseModel):
    # Only places are asked for
    prediction: _Prediction = Field(alias="placePrediction")


class _Suggestions(BaseModel):
    suggestions: list[_Suggested] = []


class _Location(BaseModel):
    # Google leaves out a zero
    latitude: float = 0
    longitude: float = 0


class _Located(BaseModel):
    location: _Location


class _Named(BaseModel):
    name: _Text = Field(default=_Text(), alias="displayName")
    address: str = Field(default="", alias="formattedAddress")


class _Detail(BaseModel):
    reason: str = ""


class _Error(BaseModel):
    details: list[_Detail] = []


class _Refused(BaseModel):
    error: _Error


class GooglePlaces:
    def __init__(self, link: Link) -> None:
        self._link = link

    async def suggest(
        self, typed: str, session: UUID, *, near: Position | None = None, language: str | None = None
    ) -> tuple[Suggestion, ...]:
        body: dict[str, Any] = {"input": typed, "sessionToken": str(session)}
        if language:
            body["languageCode"] = language
        if near:
            center = {"latitude": near.latitude, "longitude": near.longitude}
            body |= {"origin": center, "locationBias": {"circle": {"center": center, "radius": _NEAR_METERS}}}
        answer = await self._link.send("POST", f"{_PLACES}:autocomplete", {"fields": _SUGGESTED}, body)
        found = (_suggestion(each.prediction) for each in read_maps(answer, _Suggestions).suggestions)
        return tuple(each for each in found if each.name)

    async def find(
        self, external_id: str, session: UUID | None = None, *, language: str | None = None
    ) -> FoundPlace | None:
        place = await self._read(external_id, "displayName,formattedAddress", session, _Named, language)
        if place is None:
            return None
        found = FoundPlace(one_line(place.name.text, CONTACT_NAME_LENGTH), one_line(place.address, ADDRESS_LENGTH))
        if not (found.name or found.address):
            raise UnreachableError
        return found

    async def locate(self, external_id: str, session: UUID | None = None) -> Position | None:
        place = await self._read(external_id, "location", session, _Located)
        return Position(place.location.latitude, place.location.longitude) if place else None

    async def _read[T: BaseModel](
        self, external_id: str, fields: str, session: UUID | None, content: type[T], language: str | None = None
    ) -> T | None:
        parameters = {"fields": fields}
        if session:
            parameters["sessionToken"] = str(session)
        if language:
            parameters["languageCode"] = language
        answer = await self._link.get(f"{_PLACES}/{external_id}", parameters)
        return None if _is_unknown(answer) else read_maps(answer, content)


def _is_unknown(answer: Answer) -> bool:
    """An ID that is no longer valid, or never was: a bad request that says nothing of the key."""
    if answer.status != HTTPStatus.BAD_REQUEST:
        return answer.status == HTTPStatus.NOT_FOUND
    try:
        details = _Refused.model_validate_json(answer.body).error.details
    except ValidationError:
        return False
    return not any(each.reason.startswith("API_KEY") for each in details)


def _suggestion(prediction: _Prediction) -> Suggestion:
    kind = next((each for each in prediction.types if each not in _NOT_KINDS), None)
    return Suggestion(
        external_id=prediction.place_id,
        name=one_line(prediction.format.main.text, CONTACT_NAME_LENGTH),
        address=one_line(prediction.format.secondary.text, ADDRESS_LENGTH),
        kind=kind.replace("_", " ").capitalize() if kind else None,
        meters=prediction.meters,
    )
