# Trips and your time zone

When you are away, and what time it is for you then ([features §7b](../spec/features/03-planning-and-time.md),
[tech §3.10](../spec/technical/03-time.md); `jess/commands/zones.py`, `jess/commands/trips/`; migrations 0133 and 0135).

## The time zone you are in

- **One clock** (`jess/commands/zones.py`): `current_zone(session)` gives `YourClock`, home's time zone except during
  each trip. It stands wherever a `ZoneInfo` does, so "07:00 on Friday" is the moment it is 07:00 where you will be on
  Friday. Without any trip it is home's own `ZoneInfo`. `zone_or_utc` is the same for what has to go on without a time
  zone.
- **Its `key` is the zone you are in now,** for words alone. The zone of another moment is `YourClock.at(moment)`. The
  clock itself can't be pickled: store the moment, or a zone.
- **Who asks it:** windows, series, routines, reminders, quiet hours, the weeks and every "today". Only what is about
  home itself reads `home_zone`: the finding of trips, and the cards about them.
- **What has a zone of its own never moves:** opening hours, a fixed series or window, a meeting, a reminder at a
  moment.
- **Crossing zones:** a local time that travelling east jumps over is the moment you set off; one that travelling west
  brings twice is the first. So a day's time comes once, in order, over clock changes too.
- **Trips that overlap:** the one that began last wins.
- **In the database,** `jess_zone_at`, `jess_your_moment` and `jess_your_day` follow the same rule, for the queries and
  triggers that need a day or a moment.

## What moves

In the change set that adds, changes or removes a trip, undo included:

- **Open occurrences** still to come of the series that follow you (`moving.py`): the same rows, at their local time
  where you will be. One that came already stays.
- **Your routines' next times** (`jess/commands/routines/following.py`). One that ran today doesn't run again in the
  day.
- **Reminders before a due date,** by a trigger. Each keeps the local time it last came for (`reminders.last_local`), so
  flying west never brings it again.

## A trip

`trips`: its place, time zone, start, end (none: until you are back), base address, whether you have a bike there
(`bike`, false unless you say so), project, and `home_time`, for one on which you keep home's time. `trip_events` has
its events of your calendars, each the way there (`goes`), a stay (`stays`) or the way back (`returns`), with its times.

- **Its project** (`projects.py`) is the one given. Else the open project with the place in its title, when there is one
  alone that no trip has: it is linked as it is, and the card says which. Else a new one, named after the place, with
  the trip's days as its time box. Removing a trip leaves its project; undoing its adding takes back the project only
  when it made one. What you have Jess prepare for the trip goes under it, as the chat is told.
- **Commands:** `trips.add`, `trips.change` and `trips.remove`, only yours: no run can use them. In a chat or a routine,
  `trips_read` reads them, and `trips_propose_add`, `trips_propose_change` and `trips_propose_remove` raise an approval
  card (`proposals.trip`), whose yes is `proposals.change_trip`. The days and times given there are on home's clock:
  without times, from the start of the first day to the end of the last.

## Found in your calendar

"Finding your trips" (`trips.look`), every 15 minutes, on once a calendar was read and there is a key for the models.
With no new or changed travel event, no model is called.

1. **Code picks the events** (`finding.py`), the 40 soonest to come: in calendars that are yours, not declined and not
   repeating, those Google made of a booking, those whose title names a flight, a train or a stay, and those with a
   place that last a night.
2. **One typed call reads them** (`look_run.py`): which belong together, the place, its time zone and its days. The run
   is tainted, with no tool: all it can do is raise a card, or close one of its own.
3. **Code checks:** the days must be those of the events. The times are the events' own, never the model's. A trip has a
   night away, through 04:00 there, whatever the zone. A flight with no way back and no stay raises nothing yet.
4. **One card,** `trips.found`: "You're in Lisbon Mon 11/01 to Fri 15/01: plan in its time?", with Plan in Lisbon time,
   Keep home time, and I'm not going. Where the time is home's, in winter and in summer, it only asks whether it is a
   trip. Nothing exists before the yes. What you answered or dismissed is never asked again for the same events.

A trip runs from setting off to being back, and its time zone applies all along: on the day you leave, from the
departure.

## When the calendar changes

After each sync (`following.py`), with no model:

- **A flight or a stay that moved** moves the trip and what follows it, and `trips.moved` says so, with Put it back.
  Times you set yourself stay.
- **An invitation that moved,** or new events that make the trip longer, or a new way there or back at another time,
  only ask (`trips.changed`): they may be someone else's words. A stay within the trip changes nothing.
- **All its events are gone:** `trips.off` asks whether it is off. The trip stays until then.
- **A card you didn't answer** closes when one of its events goes, and what is left is read again: the same trip is then
  asked anew.

## The device's time zone

The app reports it (`PUT /api/settings/device`). When it changes to another clock than home's, and no trip or card on
one fits, `trips.device` asks once (`device.py`): plan there while you are there, live there now, or keep home's time.
Until the answer, nothing moves.

- **While I'm here** is a trip with no end: it ends when a device reports home's clock again.
- **The same zone** isn't asked about again within 14 days.
- **With no home time zone set,** the first one reported stands for it, and is kept as home's when another is reported.

## What a trip changes in your plan

The plan reads all of it from the trips at each replan (`jess/commands/planning/away.py`), so a trip that is off gives
everything back.

- **The days you travel** have at most 2 hours of planned tasks: a rule of the kind `limit_travel_day`, written with
  [the other defaults](scheduling.md), that you change or remove in Schedule rules. "When possible", it gives way for
  urgent work only, as the [daily limit](scheduling.md#days-longer-than-your-limit) does; meetings don't count in it.
  They are the days a trip begins and ends, at home, and those of the events of its way there and back.
- **Due dates further out** count those days, and what waits for home, as the weeks planned do.
- **Nothing is learned** about [your pace](scheduling.md#what-is-learned) from the days of a trip, the first and the
  last included.

### What waits until you are home

A task that can only be done at home isn't planned during the trip. From four weeks before one, the worker looks at your
open tasks (`placing.py`), but for those under the trip's project:

1. **Those with a place,** by code: whether it is in your city, within the distance of your travel rules from home. Only
   the answer is kept (`trip_items`), never where the place is. A place nobody finds counts as in your city. Google Maps
   that doesn't answer is asked again after 30 minutes. A task that gets another place is looked at again.
2. **The others,** in one typed call for the trip (`wait_run.py`, run `trips.wait_run`), up to 200 of them, those due
   first. It is tainted, with no tool, and all it can do is have a task wait. A call that failed is tried again, up to
   three calls in all. Without a key for Google Maps or a home, it reads those with a place too. One added after the
   call, without a place, is planned as any other.

- **It holds at once** (`trips.hold`): the task's times during the trip are freed, but for one you pinned. The next plan
  gives it a time after the trip, or before it. One due during the trip is looked at anew right away, as a new task is:
  it goes before the trip, or its card says it doesn't fit. So it is for all that waits when the trip's dates change,
  by you, by your calendar or by an undo.
- **One card for a trip** (`trips.waits`) lists them, up to 100. A yes can leave out any of them (`left_out`), which are
  then planned on the trip, and a no leaves out all (`trips.answer_waits`). What you said is never judged again, nor is
  a task whose hold you undid in Activity. When more wait later, the card is about those alone. It is asked anew when
  one it lists no longer waits, a yes holds only what still waits, and it closes when nothing waits any more, or the
  trip is removed or over.
- **It didn't slip:** a time that passes during the trip isn't taken for one that slipped, nor ever counted as put off.

### Getting around there

- **From where you stay:** during the trip, the base address is where each day starts and ends, for the
  [travel blocks](travel.md#travel-blocks) and the plan (`jess/commands/travel/stays.py`). Without one, the way isn't
  known, and says so (`no_base`).
- **The first and the last day,** an appointment or a planned task nearer to home than to where you stay has its way
  from home, by your usual ways (`Ways.based`). Without a base address, that is what is in your city.
  Between two that start from different ones, home and where you stay, no trip goes straight from one to the other, even
  within three hours: each has its own way.
- **On foot** up to the distance you walk, else **by public transport**, then a taxi when nothing else does
  (`on_a_trip`). By bike only when you said there is one. A trip by another mode you ask for stays so.
- **A flight or a train of the trip** has its way there, from home or from where you stay, without your bike, and none
  back. What you go to before it that day is in the same chain: less than three hours before, you go straight from
  there. One that follows another has none, nor has the stay itself. The way home from where you land isn't planned.
- **A task near where you stay,** nearer than to home, has its way from there, and is planned during the trip when it
  has the room.

## On screen

`web/src/routes/trips/`, from `plan-time-off.js` ("Lisbon trip") and `plan-week.js` ("Next week").

- **The cards** (`web/src/routes/inbox/trip-cards.tsx`), from the typed data beside each decision
  (`jess/commands/decisions/trip.py`):
  - **A trip:** what moves with you, what stays put, the travel days with the most planned on them, where you stay,
    getting around and the project (`rules.tsx`), then the day you leave, the next and the
    one you are back in its time, with your events (`preview.tsx`); on a phone, the second alone.
    Planned tasks aren't shown before your yes, as the plan isn't made yet, and the card says that what waits for home
    is asked after it.
  - **What waits for home:** a tick for each task. An unticked one is planned during the trip.
  - **Another time zone without a trip:** the time there and at home, and what each answer does.
- **Its page,** `/trips/<id>`, opened from its band in the Week, its project or the card of what waits: the same,
  with your planned tasks and a tick for each task that waits for home, Change it and Remove the trip, each with undo.
- **Its project's page** has its dates, place and where you stay, with the same form (`form.tsx`). Its days are on
  home's clock, and each keeps its time.
- **The week in its time** (`zones.ts`, `in-your-time.tsx`): the formatter takes the zones you go through, and writes
  each moment by the clock of then. What begins as you leave is by the clock you leave, so a flight at 09:00 from home
  starts at 09:00. The bands: [the Week](web-plan.md#the-week).

| Route | What it does |
| --- | --- |
| `GET /api/trips` | Your trips, home's time zone, and each moment your time zone changes |
| `GET /api/trips/{trip_id}` | One, with the tasks that wait for home or that you left out |
| `PATCH /api/trips/{trip_id}` | Changes only what is given (`trips.change`) |
| `DELETE /api/trips/{trip_id}` | Removes it (`trips.remove`) |
| `PUT /api/trips/{trip_id}/waits/{item_id}` | Has a task wait for home, or not (`trips.set_wait`) |

## Tests

`tests/test_zones.py` (each day once and in order, over trips both ways and clock changes, as a property),
`tests/test_trips.py` (what moves and what stays, undo, nothing twice, the database's clock, the device),
`tests/test_trips_found.py` (what is a trip, one card, a flight that moves, a trip that is off),
`tests/test_trips_plan.py` (what a trip changes in the plan), `tests/test_trips_travel.py` (getting around there),
`tests/test_trips_page.py` (its page, its days and its ticks), `tests/test_trips_security.py` (an
invitation that names a far place, your tasks read before a trip), and a bank's hours on a trip in
`tests/test_can_happen.py`.

On screen: `web/src/routes/trips/trips.test.tsx`, `web/src/routes/week/arrange.test.ts` (a day in two time zones),
`web/src/lib/format.test.ts`, and the journey `web/e2e/trip.spec.ts`.
