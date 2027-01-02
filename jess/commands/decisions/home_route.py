"""What the Inbox shows beside the offer to browse from home."""

from typing import Literal

from pydantic import BaseModel


class HomeRouteBeside(BaseModel, frozen=True):
    """The offer to go out from your home: what changes is the same for everyone, so the app says it."""

    kind: Literal["home_route"] = "home_route"
