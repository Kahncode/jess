"""The adapter of each provider: the only module that imports one."""

from collections.abc import Mapping
from datetime import date

from jess.providers.auto_reply import AutoReplyProvider
from jess.providers.calendars import CalendarProvider
from jess.providers.contacts import ContactsProvider
from jess.providers.files import FilesProvider
from jess.providers.google.auto_reply import GoogleAutoReply
from jess.providers.google.calendars import GoogleCalendars
from jess.providers.google.contacts import GoogleContacts
from jess.providers.google.drive import GoogleDrive
from jess.providers.google.drive_projects import GoogleProjectFiles
from jess.providers.google.events import page_for
from jess.providers.google.mail import GoogleMail
from jess.providers.google.places import GooglePlaces
from jess.providers.google.routes import GoogleRoutes
from jess.providers.link import Link
from jess.providers.mail import MailProvider
from jess.providers.places import PlacesProvider
from jess.providers.project_files import ProjectFilesProvider
from jess.providers.routes import RoutesProvider
from shared.mail_contract import MailLabel
from shared.sign_in_contract import Provider


def calendars_of(provider: Provider, link: Link, project: str) -> CalendarProvider:
    """`project`: the provider's project the account's app belongs to."""
    match provider:
        case Provider.GOOGLE:
            return GoogleCalendars(link, project)


def contacts_of(provider: Provider, link: Link, project: str) -> ContactsProvider:
    match provider:
        case Provider.GOOGLE:
            return GoogleContacts(link, project)


def files_of(provider: Provider, link: Link, project: str) -> FilesProvider:
    match provider:
        case Provider.GOOGLE:
            return GoogleDrive(link, project)


def project_files_of(provider: Provider, link: Link, project: str) -> ProjectFilesProvider:
    match provider:
        case Provider.GOOGLE:
            return GoogleProjectFiles(link, project)


def mail_of(provider: Provider, link: Link, project: str, labels: Mapping[MailLabel, str]) -> MailProvider:
    """`labels`: the provider's id of each of Jess's labels, as `ready_labels` gave them."""
    match provider:
        case Provider.GOOGLE:
            return GoogleMail(link, project, labels)


def auto_reply_of(provider: Provider, link: Link, project: str) -> AutoReplyProvider:
    match provider:
        case Provider.GOOGLE:
            return GoogleAutoReply(link, project)


def places_of(link: Link) -> PlacesProvider:
    """The one that looks places up, with your Google Maps key: `link` sends it."""
    return GooglePlaces(link)


def routes_of(link: Link) -> RoutesProvider:
    """The one that says how long a trip takes, with the same key."""
    return GoogleRoutes(link)


def event_page(provider: Provider, link: str, address: str) -> str:
    """The provider's page of an event, for the account known by this address."""
    match provider:
        case Provider.GOOGLE:
            return page_for(link, address)


def thread_page(provider: Provider, thread_id: str, address: str) -> str:
    """The provider's page of a thread of emails, for the same account."""
    match provider:
        case Provider.GOOGLE:
            return page_for(f"https://mail.google.com/mail/#all/{thread_id}", address)


def day_page(provider: Provider, day: date, address: str) -> str:
    """The provider's page of a day of the calendar, for the same account."""
    match provider:
        case Provider.GOOGLE:
            return page_for(f"https://calendar.google.com/calendar/r/day/{day.year}/{day.month}/{day.day}", address)


def mail_page(provider: Provider, thread_id: str, address: str) -> str:
    """The provider's page of a thread, with its draft open in it."""
    match provider:
        case Provider.GOOGLE:
            return page_for(f"https://mail.google.com/mail/#all/{thread_id}", address)


def auto_reply_page(provider: Provider, address: str) -> str:
    """The provider's page where you set the automatic reply yourself."""
    match provider:
        case Provider.GOOGLE:
            return page_for("https://mail.google.com/mail/#settings/general", address)
