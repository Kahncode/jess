"""What is shown beside the card about an address: what was checked, and where it and the usual one come from."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.recipient import RecipientBeside
from jess.commands.effects.recipients.findings import CheckedAddress, Found, first_large
from jess.commands.people.views import Channel
from jess.db.contact_models import ContactMade
from jess.db.mail_models import EmailRow
from jess.db.people_models import ContactAddress


async def recipient_beside(session: AsyncSession, checked: tuple[CheckedAddress, ...]) -> RecipientBeside | None:
    about = first_large(checked) or (checked[0] if len(checked) == 1 else None)
    if about is None:
        return None
    row, email, contact = ContactAddress, EmailRow, ContactMade
    claims = (
        select(row.claimed_by)
        .where(func.lower(row.address) == about.address, row.channel == Channel.EMAIL, row.claimed_by.is_not(None))
        .order_by(row.id)
        .limit(1)
    )
    first = select(func.min(email.at)).where(~email.sent, func.lower(email.sender) == about.address)
    usual = select(func.count(), func.min(contact.at)).where(
        contact.address == (about.usual or ""), contact.channel == "email"
    )
    emails, since = (await session.execute(usual)).one()
    return RecipientBeside(
        person=about.person,
        company=about.company,
        name_fits=about.said.name_fits,
        # Told without a model
        company_fits=False if Found.FREE_MAILBOX in about.found else about.said.company_fits,
        gets_mail=about.said.gets_mail,
        registered_on=about.said.registered_on,
        warned=about.large,
        has_usual=about.usual is not None,
        claimed_by=(await session.execute(claims)).scalar_one_or_none(),
        first_email_at=(await session.execute(first)).scalar_one(),
        usual_emails=emails,
        usual_since=since,
    )
