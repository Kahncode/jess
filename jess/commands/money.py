"""Money as the API gives it: a number, exact enough to show, never to add up."""

from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer

Dollars = Annotated[Decimal, PlainSerializer(float, return_type=float)]
