"""Google Maps' places, from the Places API (New). Each request asks only for the fields read here: Google bills by them."""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from jess.providers.contacts import ADDRESS_LENGTH, CONTACT_NAME_LENGTH
from jess.providers.google.contacts import one_line
from jess.providers.link import Answer, Link
from jess.providers.places import FoundPlace, Position, Suggestion
from jess.providers.problems import ClientRefusedError, RateLimitedError, UnreachableError
from shared.core.logging import get_logger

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
_REFUSED = frozenset({HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN})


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


class _Place(_Located):
    address: str = Field(alias="formattedAddress")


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
        found = (_suggestion(each.prediction) for each in _read(answer, _Suggestions).suggestions)
        return tuple(each for each in found if each.name)

    async def find(self, external_id: str, session: UUID, *, language: str | None = None) -> FoundPlace:
        parameters = {"fields": "formattedAddress,location", "sessionToken": str(session)}
        if language:
            parameters["languageCode"] = language
        place = _read(await self._link.get(f"{_PLACES}/{external_id}", parameters), _Place)
        if not (address := one_line(place.address, ADDRESS_LENGTH)):
            raise UnreachableError
        return FoundPlace(address=address, position=_position(place))

    async def locate(self, external_id: str, session: UUID) -> Position:
        parameters = {"fields": "location", "sessionToken": str(session)}
        return _position(_read(await self._link.get(f"{_PLACES}/{external_id}", parameters), _Located))


def _position(place: _Located) -> Position:
    return Position(place.location.latitude, place.location.longitude)


def _suggestion(prediction: _Prediction) -> Suggestion:
    kind = next((each for each in prediction.types if each not in _NOT_KINDS), None)
    return Suggestion(
        external_id=prediction.place_id,
        name=one_line(prediction.format.main.text, CONTACT_NAME_LENGTH),
        address=one_line(prediction.format.secondary.text, ADDRESS_LENGTH),
        kind=kind.replace("_", " ").capitalize() if kind else None,
        meters=prediction.meters,
    )


def _read[T: BaseModel](answer: Answer, content: type[T]) -> T:
    if answer.status == HTTPStatus.OK:
        try:
            return content.model_validate_json(answer.body)
        except ValidationError:
            get_logger().warning("An answer of Google Maps couldn't be read", content=content.__name__)
            raise UnreachableError from None
    get_logger().warning("Google Maps refused a request", status=answer.status)
    if answer.status == HTTPStatus.TOO_MANY_REQUESTS:
        raise RateLimitedError(answer.retry_after)
    # A key that is wrong is a bad request to Google, one without billing or its API a forbidden one
    raise ClientRefusedError if answer.status in _REFUSED else UnreachableError
