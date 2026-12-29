"""
A skill's recorded example (tech §4.6): one input, and the typed answer a model that follows the skill must give.

    {"given": "Notes of a meeting…",
     "answer": {"decided": {"asks": "How many things were decided", "is": 2},
                "tone": {"asks": "Its tone", "is": "plain", "one_of": ["plain", "formal"]}}}

Code compares the two: an answer is a number, a yes or no, or one of a few words, never a text someone has to judge.
"""

from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    ValidationError,
    create_model,
    model_validator,
)

_FIELDS_MAX = 8


class BadExampleError(ValueError):
    pass


class Expected(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # What the model is asked for
    asks: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    is_: StrictBool | StrictInt | str = Field(alias="is")
    # What a word may be
    one_of: Annotated[list[str], Field(min_length=2, max_length=10)] | None = None

    @model_validator(mode="after")
    def _typed(self) -> Self:
        if isinstance(self.is_, str) != (self.one_of is not None):
            msg = "a word comes with the words it may be, in one_of, and a number or a yes or no without"
            raise ValueError(msg)
        if self.one_of is not None and self.is_ not in self.one_of:
            msg = "the word it must be is one of one_of"
            raise ValueError(msg)
        return self


class Example(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    given: Annotated[str, StringConstraints(min_length=1)]
    answer: Annotated[
        dict[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")], Expected],
        Field(min_length=1, max_length=_FIELDS_MAX),
    ]

    def answers(self) -> type[BaseModel]:
        """What the model answers with: the questions, and never what they must come to."""
        fields: dict[str, Any] = {
            name: (_type(each), Field(description=each.asks)) for name, each in self.answer.items()
        }
        return create_model("Answer", __config__=ConfigDict(extra="forbid"), **fields)

    def wrong(self, given: BaseModel) -> list[str]:
        """The names of what isn't as it must be. Empty: it passed."""
        said = given.model_dump()
        return [name for name, each in self.answer.items() if said[name] != each.is_]


def _type(expected: Expected) -> Any:  # noqa: ANN401 - a type made of values
    if expected.one_of is not None:
        return Literal[tuple(expected.one_of)]
    return bool if isinstance(expected.is_, bool) else int


def read_example(text: str) -> Example:
    try:
        return Example.model_validate_json(text)
    except ValidationError as error:
        each = error.errors()[0]
        msg = f"{'.'.join(map(str, each['loc'])) or 'it'}: {each['msg']}"
        raise BadExampleError(msg) from None
