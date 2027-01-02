"""
The places models come from (tech §4.3, D212), each behind the same interface (`base.ModelPlace`).

Its list of models, making the model that answers, what an answer used, and what a failure of it means. What Jess says of
each, and its key, are `jess.commands.models.places`'.
"""

from jess.ai.places.anthropic import AnthropicPlace
from jess.ai.places.base import ModelPlace
from jess.ai.places.openai import OpenAIPlace
from jess.ai.places.openrouter import OpenRouterPlace
from shared.models_contract import Place

PLACES: dict[Place, ModelPlace] = {
    each.about.place: each for each in (OpenRouterPlace(), OpenAIPlace(), AnthropicPlace())
}

__all__ = ["PLACES", "ModelPlace"]
