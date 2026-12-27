"""What the Inbox shows beside an approval about whom it goes to (D133)."""

from datetime import date, datetime

from pydantic import BaseModel


class RecipientBeside(BaseModel, frozen=True):
    """What was checked of the address an approval is about. None: not known, or it couldn't be checked."""

    # Who it should be
    person: str | None
    company: str | None
    name_fits: bool | None
    company_fits: bool | None
    gets_mail: bool | None
    registered_on: date | None
    # The card warns in large
    warned: bool
    # You know another address of theirs, which the card shows beside it
    has_usual: bool
    # Where the address comes from: who says it is theirs, and the first email from it
    claimed_by: str | None
    first_email_at: datetime | None
    # How many emails to and from the usual one, and since when
    usual_emails: int
    usual_since: datetime | None
