"""What every adapter of `ContactsProvider` must do (tech §5.1): the same tests run against each."""

from abc import ABC, abstractmethod
from enum import StrEnum

import pytest

from jess.providers.contacts import Contact, ContactsProvider
from jess.providers.problems import Problem, ProviderError


class ContactsSituation(StrEnum):
    # `Mar` finds Marta Example, with two emails and two postal addresses, the first over two lines, then Marc Sample,
    # with neither, then one with no name
    FOUND = "found"
    NOBODY = "nobody"
    PERMISSION_MISSING = "permission_missing"
    API_SWITCHED_OFF = "api_switched_off"
    SIGN_IN_ENDED = "sign_in_ended"
    UNREACHABLE = "unreachable"
    # An answer that isn't the provider's own
    UNREADABLE = "unreadable"


class ContactsContract(ABC):
    @abstractmethod
    def provider(self, situation: ContactsSituation) -> ContactsProvider:
        """The adapter, in this situation."""

    async def test_contacts_are_found_by_name_with_their_emails_and_one_line_addresses(self) -> None:
        marta, marc = await self.provider(ContactsSituation.FOUND).find("Mar")

        assert (marta.name, marta.emails) == ("Marta Example", ("marta@example.com", "marta@contoso.example"))
        assert marta.addresses == ("Rue Basse 4, 1000 Exampleton", "Contoso, Quai 7, Exampleton")
        assert marc == Contact(external_id=marc.external_id, name="Marc Sample", emails=(), addresses=())
        assert marta.external_id != marc.external_id

    async def test_nobody_of_that_name_is_no_problem(self) -> None:
        assert await self.provider(ContactsSituation.NOBODY).find("Zoe") == ()

    @pytest.mark.parametrize(
        ("situation", "problem"),
        [
            (ContactsSituation.PERMISSION_MISSING, Problem.PERMISSION_MISSING),
            (ContactsSituation.API_SWITCHED_OFF, Problem.API_SWITCHED_OFF),
            (ContactsSituation.SIGN_IN_ENDED, Problem.SIGN_IN_ENDED),
            (ContactsSituation.UNREACHABLE, Problem.UNREACHABLE),
            (ContactsSituation.UNREADABLE, Problem.UNREACHABLE),
        ],
    )
    async def test_each_failure_is_a_typed_problem(self, situation: ContactsSituation, problem: Problem) -> None:
        with pytest.raises(ProviderError) as raised:
            await self.provider(situation).find("Mar")

        assert raised.value.problem is problem
