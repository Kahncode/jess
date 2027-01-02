# Travel, as built

How long it takes to get somewhere, and the time kept for it in the plan. The other parts of planning:
[scheduling](scheduling.md).

## Travel times

How long it takes to go from one place to another, and which way you would go
([tech §3.7](../spec/technical/03-time.md), [D89](../spec/decisions/d051-d100.md); migration 0036):
`jess/commands/travel/`, `jess/providers/routes.py`, `jess/api/travel.py`. The [travel blocks](#travel-blocks) and a
[replan](replanning.md#replanning) ask.

- **To ask:** `travel_time(travel, trip, mode)` of `times.py`, by one mode, or `choose_mode(travel, trip, available)` of
  `choosing.py`, by your rules. `Travel` holds what the question needs, with a `RouteMemory` and a `PlaceMemory` that
  whoever asks keeps from one to the next. A trip is two positions and a moment, when you leave or when you must be
  there.
- **The time:** the route and a buffer, apart: waiting for a taxi (which is the drive), parking the bike. By public
  transport the route counts the wait, until the first departure or after arriving ahead of time, so leaving that long
  before is enough. By car it counts the traffic usual at the moment given, also when that is when you must be there.
- **The rules:** one row of `travel_rules`, once you changed one (`GET`/`PATCH /api/travel-rules`, the command
  `travel.change_rules`, undone as any other). `TravelRules` of `rules.py` holds the defaults: bike in your city, public
  transport elsewhere or beyond 8 km; your city is within 10 km of home; a taxi takes 10 minutes to come, parking the
  bike 5. Distances are in a straight line. [On a trip](trips.md#getting-around-there), it is on foot or by public
  transport.
- **The choice** comes with its `reason`: `in_your_city`, `too_far`, `outside_your_city`, `on_a_trip`. When that mode
  has no route, or takes longer than the time available, public transport (or what you set for elsewhere) is tried, then
  walking up to 2 km, then a taxi: `usual_has_no_route` or `usual_too_slow`, with the mode it stands in for. When
  nothing is quick enough, `in_time` is false.
- **Not known:** `Unknown`, with why: `no_key`, `key_refused`, `no_answer`, `no_position` (an address kept as typed),
  `no_home`, `no_base`, `home_not_found`, `no_route`, `no_timetable` (public transport more than 100 days ahead, or 7
  back). A mode that couldn't be asked is never passed over for the next.
- **The memory:** `memory.py` keeps each answer 10 minutes, in the process alone, and two questions at once for one trip
  make one request. Google's terms let no travel time be stored: never write one to the database. A
  [travel block](#travel-blocks) keeps only when it starts and ends, as its event does. A failure isn't kept.
- **The broker:** `jess_secrets/google/route_request.py` lets `computeRoutes` out from one position to another, by four
  modes, asking for times alone, and writes its body again from what it read. Any other request, field or mode is
  refused.
- **For a screen:** Google asks for its attribution, and for a warning beside each route by bike or on foot, which it
  calls beta: paths may be missing.
- **Tests:** `tests/test_travel.py` (each rule, each unknown, one request for one trip), `tests/test_maps_key.py` (what
  the broker refuses, no key in an answer or a log), with `tests/fake_google/routes_api.py`, which the nightly stack's
  fake Google answers with too.

## Travel blocks

The way to and from anything with a place, in your main calendar as busy
([features §7](../spec/features/03-planning-and-time.md), [tech §3.7](../spec/technical/03-time.md),
[D80, D92](../spec/decisions/d051-d100.md); migrations 0040 and 0051): `jess/commands/travel/`, `jess/api/travel.py`.
The [Week](web-plan.md#the-week) shows them, and [Today](web-today.md#today) those that have a time.

- **What gets travel** (`stops.py`): a busy event at times, in a calendar of your own, that you made or accepted, and a
  planned block whose task has a place. Not an event Jess wrote, one on whole days, one Google made from a mail, nor the
  same meeting twice when two of your calendars have it. `physical.py` cuts an event's place down to an address, and
  drops links, phone numbers, the names of calling services and rooms. It works from a list of words, so a rare place
  may be missed.
- **From where to where** (`between.py`, `working_out.py`): each day, the place before and the place after, on any
  calendar, else home, the one default place Settings has, or [where you stay on a trip](trips.md#getting-around-there).
  With less than 3 hours between two places there is one trip, straight from one to the other; with more, home and back
  out when both trips fit.
  - When a passing failure leaves that unknown, neither is written, and both are tried again.
  - What began on an earlier day and still goes on keeps its way back.
  - Within 150 m is the same place, with no trip. A place inside another appointment somewhere else has no trip and is
    flagged.
- **The times:** by your rules, or by the mode you asked for, rounded up to 5 minutes. The way there ends when the event
  begins, the way back starts when it ends. A trip that can't be made in time leaves as soon as you can, with `in_time`
  false.
- **Where it is written** (`writing.py`): the main calendar of the event's account, or of the account of the task's
  space (that of the Jess calendar when the space has none). The event says how you go ("Travel by bike") and none of
  the words of what it is for. `secrets` checks each write again: Jess's mark, no guest
  ([the broker](calendars.md#writing-in-the-calendars)).
- **Following** (`situation.py`, `following.py`): each row of `travel_blocks` keeps a digest of all it was worked out
  from.
  - After each sync and each plan, the job `travel.follow` is queued when a trip of the next 35 days no longer has the
    digest it would have now, or is for nothing any more. It works the trips out with no lock held, then writes each
    account's under the lock that keeps syncs away, after checking they still hold (`travel.write`).
  - A changed trip keeps its event.
  - An account that can't be written stops no other.
  - What failed for a passing reason is tried again after 10 minutes, then twice as long each time, up to 6 hours.
- **Yours** (`yours.py`): a trip you moved or deleted in Google is read there again, and from then on stays as you left
  it, even when its event moves or goes (`travel.follow_google`, a change set of yours). What you undo in Activity isn't
  written again, until what it is for changes.
- **One trip by another mode** (`changing.py`): `POST /api/travel/{id}/mode`, with null for your rules again
  (`travel.change_mode`). Kept through every later recomputing, as long as its event or block is there. A trip you had
  moved or deleted is Jess's again then.
- **How long each way takes** (`other_ways.py`): `GET /api/travel/{id}/ways` asks Google Maps for the trip by bike,
  public transport, taxi and on foot, and by car first when that is how you go: the minutes on the way, those to park or
  be picked up, when you would leave, or why it isn't known. Within ten minutes nothing is asked twice, and nothing is
  stored. 409 `trip_over` once it is past, or its event has changed.
- **No time, no block:** the row says why, as for the [travel times](#travel-times), and `place_not_found`,
  `during_another`, `not_allowed` (you didn't allow travel time for that account, or there is no account to write it in)
  or `not_written`. `GET /api/travel?starts_at=…&ends_at=…` gives the trips of a period and these reasons, each with its
  event or block. Origin and destination may be someone else's words.
- **A place is an address or an ID:** the address goes to Google Maps as the text to look up, and to no other service. A
  place picked from Google Maps is asked for by its ID, once per replan, and an ID Google no longer knows is
  `place_not_found`, never a search by its words. Its trip keeps your words and `origin_place_id` or
  `destination_place_id` (migration 0051), by which a screen asks what it is called now ([places](calendars.md#places)).
  No model reads what Google says.
- **Tests:** `tests/test_travel_blocks.py` and `tests/test_travel_later.py`, on `tests/traveller.py`.
