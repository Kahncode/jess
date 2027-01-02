# Accounts, calendars and places, as built

The accounts you connect, the copy of their calendars, what Jess writes in them, and places.

## Connected accounts

Google accounts and their calendars (tech §5.1, D67, D69; migrations 0025, 0029 and 0030). What is in the calendars:
[the calendar copy](#the-calendar-copy). What Jess writes there: [writing in the calendars](#writing-in-the-calendars).
The screens: [Connections](web-connections.md), [the onboarding](web-settings.md#the-onboarding) and
[the Week](web-plan.md#the-week).

- **A connection** (`connections`, `jess/commands/connections/`) is one account: provider, kind (`personal` or `work`),
  space, the provider's stable account id, name, what was granted, the project of its app, and its health, written by
  commands.
  - Its name in the vault is `google:<id>`, and the inventory's secrets with that name are its own, listed with it. It
    starts `broken`, `not_signed_in`.
  - Removing a space with `move_to` moves its connections too, but not its [time off](time-off.md), which ends. Until
    its first sign-in, `PATCH /api/connections/{id}` changes its kind or space (`409 signed_in_already` afterwards);
    another kind is another app, so its client ID and secret are deleted.
- **Its app:** `POST /api/connections/{id}/client/fields` opens a secure field for
  `{"client_id": …, "client_secret": …}`, kept as one secret of kind `oauth_client`. No other field takes that kind, nor
  `oauth_token`: a token comes from a sign-in only. A sign-in belongs to the app it was made with: with another client
  ID, its next refresh answers `sign_in_ended` until you sign in again. Starting a sign-in keeps the client ID, which
  isn't a secret, in `connections.client_id` (migration 0029): the screens show it again, and open Google's pages in its
  project.
- **Signing in** (`jess_secrets/google/`): `POST /api/connections/{id}/sign-in` answers with Google's address, which
  `secrets` builds with a state, PKCE and offline access.
  - The state is good once, for 10 minutes, and only its hash is kept, in memory.
  - Google sends the browser to `<address>/oauth/google/callback`, built from Jess's configured address.
  - The browser comes from another site, so without the session's cookie: the route is outside `/api`, and only the
    state proves the request; `secrets` says whose sign-in it is.
  - `jess` passes the code on, masked in its log, and redirects to `/settings/connections?connected=<id>` (`reconnected`
    when it had been set up before: read, with no box left unticked, or broken since), or
    `?sign_in=<refusal>&connection=<id>` (`SignInRefusal` in `shared/sign_in_contract.py`).
- **The account's own:** the account id comes from the ID token (`openid`). Signing in with another account than the
  connection's is refused (`other_account`), and so is one connected already (`account_connected`). `secrets` compares
  with its own copies, as they are when the sign-in finishes, and with what `jess` knew when it started, so the rule
  holds for two sign-ins under way at once and after a new vault.
- **Tokens:** the refresh token is in the vault, with the account id and what was granted. Access tokens live in the
  memory of `secrets` only, are refreshed 5 minutes before they end, once for all the requests that wait, and once more
  when Google refuses one early. A refused refresh deletes nothing.
- **What goes out** (`jess_secrets/google/allowlist.py`): beside the [writes](#writing-in-the-calendars),
  [mail](mail.md#what-the-broker-lets-out) and [Drive](drive.md#what-the-vault-lets-through), `GET` only, without a
  body, for the calendar list, one calendar of it, a calendar's events, one event, and the contacts, listed or searched
  by name, each with its listed parameters, and no header but `Accept` and `If-None-Match`. The path is matched as it
  will be sent: an encoded letter, slash or dot is refused. Everything else answers `403 address_not_allowed`.
- **The provider interface** (`jess/providers/`): `CalendarProvider` lists the calendars (`AccountCalendars`), and reads
  one's events whole for a period or what changed since a token (`ReadEvents`, in `events.py`), or raises one typed
  `ProviderError`; a token the provider no longer takes is a `TokenRefusedError`, which isn't a problem of the account.
  - It also makes the Jess calendar, and reads, creates, changes and deletes one event (`EventContent` and `KeptEvent`,
    in `writing.py`), and changes only the given fields of an event of yours (`change_own_event`); a write that was
    refused raises a `WriteError`, and nothing was written.
  - `ContactsProvider` (`contacts.py`) says whether the contacts can be read, finds some by name, with their email and
    postal addresses, and gives everyone with an email address; it changes none.
  - The Google adapter, `jess/providers/google/`, is imported by `jess/providers/registry.py` alone, which import-linter
    checks.
  - `tests/calendar_contract.py` holds the tests any adapter passes; the recorded answers are in
    `tests/recordings/google/`, all invented, and `tests/fake_google/` serves them with a sign-in of its own, and events
    and contacts ([the end-to-end stack](stack.md#end-to-end-stack)).
- **Reading an account:** after a sign-in, with `POST /api/connections/{id}/test` and at each
  [sync](#the-calendar-copy), its calendars are stored with name, color, role and which is the main one, hidden ones
  included; the connection takes the main one's address as its name.
  - The test answers 200 with the typed `problem`, or null, whatever Google said.
  - A lasting problem (`not_signed_in`, `sign_in_ended`, `client_refused`, `permission_missing`, `api_switched_off` with
    the project's number, `refused_by_organization`) marks the connection `broken` and keeps its calendars;
    `rate_limited` and `unreachable` pass by themselves and leave its health.
  - `expiring` is worked out when read: the sign-in ends within a week.
  - The test also reads one contact, and answers what stopped it in `contacts`, which leaves the health alone: calendars
    work without them. With mail on, `mail` says the same of the [mailbox](mail.md), and whether the sign-in could send.
- **Last read** is in `connection_reads`, a bookkeeping table, so reads that find nothing new leave Activity alone. It
  also holds when the account is read next, and what stopped the last read.
- **Without the permission to read events**, the calendars are listed all the same, and the connection is broken:
  `permission_missing`, `events_read`.
- **When an account stops working** (`jess/commands/connections/incidents.py`): `connections.broken_since` says since
  when, for an account that was read before; a problem that passes sets nothing, nor does a setup not done yet.
  - Every read calls `follow_health`: one Inbox card, `connections.ended`, for each incident.
  - No answer closes it (its kind is `standing`, listed by its time): it closes by itself once the account has no
    lasting problem, or is removed. It takes the place of the card of a sign-in that ends soon.
  - Beside it, the account, the problem, its last read and the accounts still read (`ConnectionBeside`).
- **After signing in again** (`jess/commands/accounts/catching_up.py`): `POST /api/connections/{id}/catch-up` reads the
  account, syncs it from its saved tokens, and looks for the Jess calendar if this account holds it. It answers with how
  many events changed since the sign-in (`connection_reads.changed`, which a sign-in sets back to 0; an event that only
  entered or left the copied period isn't counted), what can't be read, and the other broken accounts planning waits
  for.
- **Removing an account** (`jess/commands/accounts/removing.py`): `DELETE /api/connections/{id}`.
  - It waits for a sync or a read of its mail under way, then has `secrets` delete every secret of the connection in one
    transaction (`DELETE /accounts`), with its open secure fields; a sign-in still under way at Google is refused when
    it comes back.
  - Then the connection, its calendars, the copy of their events, what was kept of its [mail](mail.md#what-is-kept),
    your [corrections of its sorting](mail-sorting.md#learning) and your [trust rules](effects.md) for it go. Without
    the vault nothing is removed.
  - Nothing is asked of Google, so Jess's access stays listed in the Google account until you remove it there.
  - Undone from Activity, the account is back as one to sign in to.
- **The Jess calendar of a removed account** (`new_home.py`): its id stays, until a new one is made. While another
  account is connected, a card (`calendars.new_home`) asks which gets a new one, or to wait. An account chosen
  (`jess_calendars.moving_to`) gets it from a job, which asks again when that account can't be used; that card stays
  open, also after signing in to that account again, until you answer. The card closes when the first account is back,
  or the new calendar is made.
- **Automations:** a routine whose `Need` names a `connection` (`needs_secret` does) and that failed or was blocked
  gives the broken account (`account`), for its Reconnect.
- **After a new vault**, the app's two codes and a sign-in bring both secrets back under their ids, ticked off by the
  read that follows.
- **Tests:** `tests/test_connections.py` (the whole, and no token, code or client secret in an answer, a log or the
  database), `tests/test_google_broker.py` (refused requests, refreshes, states), `tests/test_google_calendars.py` (the
  contract), `tests/test_connection_setup.py` (contacts, the kept client ID, changing an account before its sign-in, the
  count ahead), `tests/test_account_incidents.py` (one card for each incident, reconnecting, removing, with the security
  test that no secret stays, and the Jess calendar's new account).

## The calendar copy

What is in the calendars, and your busy time (tech §2.3, D68, D77; migration 0026; `jess/commands/calendars/`,
`jess/worker/calendars.py`).

- **`calendar_events`:** one row per event, a repeating one as its single dates: Google's id, the series' and the
  meeting's (`uid`), title, description, place, times (`starts_at`, `ends_at`) or whole days (`starts_on`, and
  `ends_on`, the day after the last), busy or free, status, your answer, kind, etag, whether Jess made it (the private
  property `jess_item`), its author and whether it is untrusted, the addresses of its other guests who didn't decline
  (`guests`, without rooms), and its page at Google (`link`, migration 0027; only an `https` address of Google's is
  kept).
  - **`calendar_syncs`:** each calendar's token, what its copy covers, when it was last read, what stopped it, and how
    many changes its reads found (`changes`, for [the change marker](time-engine.md#conditions-on-a-calendar-event)).
- **A sync** (`syncing.py`) reads an account's list of calendars, then each calendar: what changed since its token, or
  all of it, from 30 days back to 12 months ahead, with a day's margin on each side. It is read whole the first time, at
  the first sync after 04:00 where you are, and when Google refuses the token. Either way, only rows that differ are
  written, and an event outside the period isn't kept. All requests come before the first write, so the live stream
  never waits for Google. One sync at a time for each account.
- **Polling:** every 15 seconds the worker queues a job for each account that is due, 90 seconds after its last read, or
  at once after a sign-in or a test that worked; none during the update pause.
  - A read skipped because the account is being written to stays due.
  - A failure of the whole account doubles the wait, up to 15 minutes. After `rate_limited`, the wait is at least what
    Google asked for (`Retry-After` in seconds, a day at most), and nothing is asked before it ends, not even for the
    busy time, which is refused.
  - One calendar that can't be read (`unreachable`, or `calendar_closed` when Google refuses that calendar alone) leaves
    the others at their pace.
  - Ended jobs of the sync are deleted. After each sync, [planning between replans](replanning.md#between-replans) looks
    for what arrived, and the meetings that ended count as [contacts with their guests](people.md#when-you-last-spoke).
  - The cards of [agreed meetings](mail-sorting.md#agreed-meetings) that are in the calendar close, and the
    [times offered](days-and-week.md#free-times-for-a-meeting) are looked at again.
  - [Time off](time-off.md) follows its events as each calendar is saved, and events that may be time off are looked for
    after the sync.
  - [Your trips](trips.md#when-the-calendar-changes) follow their flights and stays.
- **Nothing is deleted when a sign-in ends:** the rows and the tokens stay, and the next sign-in goes on from them. A
  calendar that left the account's list goes, with its events.
- **Busy time** (`busy_time` in `busy.py`): syncs every account, then answers `BusyTime`, one range per meeting, or
  `BusyRefused`, with each calendar that couldn't be read and its problem, or the period the copy covers when the one
  asked for goes past it.
  - Whole days are from midnight to midnight [where you are](trips.md) (with neither a home time zone nor the device's,
    `NoTimeZoneError` is raised).
  - Free and declined events, and those without length, don't count; tentative and unanswered ones do.
  - The same meeting (one `uid` at one time) in several calendars is one range.
  - `out_of_office` is for your own absences: those on an account's main calendar.
  - `time_off` is for an event that makes a space off ([time off](time-off.md)): a plan avoids it for that space alone.
  - An account you never signed in to is left out.
  - `copied_busy_time` answers the same from the copy as it is, for who has just had it synced.
- **Untrusted** (`is_untrusted` in `saving.py`): an event is trusted only when its author is one of your accounts, one
  of them or the calendar itself runs it, its guests can't rewrite it, the calendar is yours (`owner`), and it is of a
  kind only you write. Google's own `self` isn't used: on a calendar shared with you, it is its owner. Google doesn't
  say who edited an event last, so on a calendar of yours that others may write, your own events count as yours. What it
  holds back from models: [other people's words](outside-words.md).
- **`GET /api/calendar/events?starts_at=…&ends_at=…`** (100 days at most): the events of a period from the copy, whole
  days also as times where you are, and every calendar's last read and problem, with `untrusted` when it isn't yours, so
  its name may be someone else's words, and `blocks`, the planned blocks of the period with their task's title, whether
  it is done and whether you pinned the block.
  - Each event has its [`notes`](meeting-notes.md), or null.
  - An event's `link` opens as its account (`authuser`).
  - An event Jess wrote for a block is left out, as the block is there, and so are
    [travel blocks](travel.md#travel-blocks), which `GET /api/travel` gives.
- **`GET /api/calendar/ahead`:** how many events each account holds in the next 12 months, the Jess calendar's left out,
  or null until all its calendars were read. Like the events, it asks Google nothing.
- **Tests:** `tests/test_calendar_copy.py`, `tests/test_busy_time.py`, `tests/test_week.py` (the period with its blocks
  and links), with the events `tests/fake_calendar.py` puts in the fake Google; the contract in
  `tests/calendar_contract.py`.

## Writing in the calendars

The Jess calendar, and events written as a whole with their undo (tech §2.7, §3.6, §5.1, D39, D79, D80; migration 0027;
`jess/commands/calendars/`). [Replanning](replanning.md#replanning) and moving a block write through it. What a
[run](runs.md) may write is narrower.

- **The Jess calendar** (`jess_calendar.py`): `POST /api/connections/{id}/jess-calendar` finds it or makes it. It looks
  for the id kept in `jess_calendars` (by the provider's ids, so it outlives the connection), then for the marker,
  `jess-instance:<the user's id>` in the description, on calendars you own. It answers `ready`; `made`; `ask`, with the
  calendars only called "Jess" or marked by another instance, until you `use` one or say `make_new`; `elsewhere` when
  another account has it; or `problem`. Nothing is written before your answer.
- **What the broker lets out** (`jess_secrets/google/writes.py`): a new calendar with this instance's marker; any event
  of the Jess calendar; on the main one, addressed as `primary`, a new event with its item's id in the private property
  `jess_item`, or one that has it; only in the Jess calendar can a change take that property off (`null`), to put back
  an event you made.
  - `secrets` checks the calendar in the account's list and keeps its id in the vault's file (`jess_calendar.py` there),
    and reads each event before it changes or deletes it: guests refuse it. Any other event of yours goes out only
    [as an effect](effects.md#your-own-events).
  - A write says `sendUpdates=none`, names one version in `If-Match`, and holds listed fields only; what is sent is
    written again from what was checked.
  - Everything else answers `403 address_not_allowed`.
- **A set of writes** (`writing.py`): each event is read first, and one that isn't the version Jess read stops the set.
  - The set is noted in `calendar_writes`, in a transaction of its own, then written one event after the other, each
    read back and compared.
  - The command that records it runs last, in a savepoint of the caller's transaction: if it fails, it lets go of the
    journal's rows before the transaction beside, which writes the outcome of the taking back, needs them.
  - On a failure those written are taken back, the last first; a write that was refused wasn't made, so its event is
    left as it is and never named. Then `calendar_write_failed` (409) says why, with what is `left`: `changed`
    meanwhile, or `unknown` without an answer.
  - Activity then tells it too.
- **Without an answer**, a write isn't sent again: reading the event says whether it was made. An event's id is Jess's
  own choice, so a new one is found.
- **Cut short** (`settling.py`): the worker's loop looks for writes still open after 5 minutes. What was written is
  taken back if it still says what Jess wrote; what can't be read yet is checked again 5 minutes later. Settling a write
  moves its `check_at` too, as [the conditions on its event](time-engine.md#conditions-on-a-calendar-event) wait for a
  later read.
- **Undo** (`undoing.py`, called by `POST /api/activity/{id}/undo`): the events are put back as another set, then the
  rows.
  - Refused with `changed_since` when an event has another version than the one Jess left, whatever changed in it.
  - Google is asked only then: the Activity entry itself compares rows alone.
  - A deleted event comes back under its id.
  - An event put back has a new version, which the write before it takes as its own, so that one can be undone in its
    turn. So does an event that a failed or cut short set wrote and Jess took back (`version_follows` in `journal.py`),
    so the undo can be tried again; a version Jess didn't give still refuses it.
  - A set recorded later ends any write of its events still waiting to be settled.
  - Emails that Jess archived or labelled are [put back](effects.md#archiving-and-labelling-emails) by the same
    route, and so is [the automatic reply](effects.md#the-automatic-reply) that was there.
- **Blocks:** `google_calendar_id` and `google_event_id`, both or neither, written with the block by the
  [plan's commands](replanning.md#replanning), or by `calendars.link_blocks`.
- **Order of the locks:** whatever writes events or blocks first holds the account's syncs (`hold_syncs`), then locks
  blocks, then the journal. So no sync takes an event of before a write for your change. Catching up after a sign-in
  holds them first too, before it writes the account's row, which a sync writes last.
- **Test calls** (`trying.py`): `POST /api/connections/{id}/test-writes` writes an event to the Jess calendar and
  removes it (`works`, `failed` with why, or `not_here`), and says whether travel time was allowed at the sign-in;
  nothing is written to the main calendar.
- **Tests:** `tests/test_google_writes.py` (the security tests of the rules), `tests/test_jess_calendar.py`,
  `tests/test_calendar_writes.py`, `tests/test_calendar_undo_again.py`, with `tests/fake_calendar_writes.py`, which
  keeps the writes that reach the fake Google and makes one fail.

## Places

Where a task happens (features §3, tech §2.2 and §5.1, D103; migrations 0031 and 0051): `jess/commands/places/`,
`jess/providers/places.py` and `contacts.py`, `jess_secrets/google/maps.py`.

- **What is kept:** `places`, where it came from (`typed`, `home`, `contact`, `google`) and its address, with a
  contact's name and ID there, and `items.place_id` pointing to it. `items.set_place` makes the place and sets it in one
  change set, so one undo takes both back; an existing place is set, or removed, with `PATCH /api/items/{id}`. The undo
  that would delete a place another item uses is refused (`rule_broken`, `known_place`). Home is the settings'
  `home_place`: changing it changes the address of the places made from it.
- **What there is to choose from:** `GET /api/places` gives home and up to three other places: those that hold what is
  typed first, then the newest; `/contacts` searches the contacts of every connected account when asked, and says in
  `unread` when one couldn't be read; `/found` asks Google Maps, with its `state` (`worked`, `no_key`, `key_refused`,
  `no_answer`), never an error, so an address can always be typed.
  - Nothing found is stored: only the one picked is, and of Google's, only its ID and the words you typed, which
    `address` then holds. Their query is left out of the request log (`@unlogged`), signed in or not.
- **Google Maps:** the adapter `jess/providers/google/places.py` asks Places for suggestions as you type, under one
  session token from the first letter to the place picked, then for the name and address of that place, so Google bills
  them as one session; only the fields used are asked for.
- **Asked again by ID:** `GET /api/places/{id}/now` gives the name and address Google Maps has now, for the places a
  screen shows, or null when it can't say (no key, key refused, no answer, an ID it no longer knows): the screen then
  shows your words, which are all that `GET /api/items/{id}`, the trips, the agents' tools and the chats have.
  - A trip asks for the position by ID, never by a search that could find another place.
  - The answers, and the positions of home and of the addresses a trip needs, are kept ten minutes in the process's
    memory (`memory.py`), and nowhere else: no position is stored.
- **Outside content:** a contact's name and address are stored and answered `untrusted`. A place from Google Maps isn't,
  as its words are yours. What a contact or Google says is shown as text.
- **The key:** the secret `google-maps`, of kind `maps_key`, under Keys and logins.
  - `POST /api/places/maps-key/fields` opens its secure field (`POST /maps-key/fields` of `secrets`), the only one that
    takes this kind; `secrets` makes one request to Places and one to Routes with the value, and saves it, in place of
    the one before, only when both answer.
  - Otherwise it answers 422 `maps_key_refused`, with what is missing for each: `wrong_key`, `no_billing`, `places_off`,
    `routes_off`, `key_limited` or `no_answer`, and the project's number when Google named it.
  - The broker puts the key in the `X-Goog-Api-Key` header, never in an address, and only on the two Places requests
    `maps.py` lists and the one to Routes that gives [travel times](travel.md#travel-times).
- **Tests:** `tests/test_places.py` (choosing, undoing, what is stored), `tests/test_google_places.py` (nothing of
  Google's in any table, calendar, log or saved day; asked again by ID; your words when it can't say),
  `tests/test_maps_key.py` (what is missing, the key's hosts, and no key in an answer or a log),
  `tests/test_google_contacts.py` (the contract of `tests/contacts_contract.py`).
