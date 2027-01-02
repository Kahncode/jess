"""
Where the models come from (tech §4.3): each place's name, which is its key's connection in the vault, and its one host.

`secrets` sends a place's key to that host alone, whatever it is asked.
"""

from enum import StrEnum


class Place(StrEnum):
    """Stored: never rename one."""

    OPENROUTER = "openrouter"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"


PLACE_HOSTS: dict[str, str] = {
    Place.OPENROUTER: "openrouter.ai",
    Place.OPENAI: "api.openai.com",
    Place.ANTHROPIC: "api.anthropic.com",
}
# OpenRouter's list of models with their prices, which needs no key
PUBLIC_LIST = f"https://{PLACE_HOSTS[Place.OPENROUTER]}/api/v1/models"
