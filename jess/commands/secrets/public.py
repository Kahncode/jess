"""Jess's calls to `secrets` about what is public: it is the only way out, and no secret is used."""

from jess.commands.secrets.calling import SecretsCalls
from shared.domain_contract import LOOKUP_SECONDS, AskDomain, DomainFacts

# Longer than `secrets` waits for the list
_LIST_SECONDS = 90


class PublicCalls(SecretsCalls):
    async def domain(self, domain: str) -> DomainFacts:
        """What is publicly known of a domain. Never pass an address: a domain is all that may leave."""
        asked = AskDomain(domain=domain).model_dump_json()
        return DomainFacts.model_validate_json(
            await self._call("POST", "/domains", body=asked, wait=LOOKUP_SECONDS + 1)
        )

    async def public_models(self) -> bytes:
        """OpenRouter's list of models with their prices. NoAnswerError: it didn't give it."""
        return await self._call("GET", "/public-models", wait=_LIST_SECONDS)
