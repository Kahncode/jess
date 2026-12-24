"""The adapter of each provider: the only module that imports one."""

from jess.providers.calendars import CalendarProvider
from jess.providers.google.calendars import GoogleCalendars
from jess.providers.google.events import page_for
from jess.providers.link import Link
from shared.sign_in_contract import Provider


def calendars_of(provider: Provider, link: Link, project: str) -> CalendarProvider:
    """`project`: the provider's project the account's app belongs to."""
    match provider:
        case Provider.GOOGLE:
            return GoogleCalendars(link, project)


def event_page(provider: Provider, link: str, address: str) -> str:
    """The provider's page of an event, for the account known by this address."""
    match provider:
        case Provider.GOOGLE:
            return page_for(link, address)
