# Trips and your time zone

When you are away, and what time it is for you then ([features §7b](../spec/features/03-planning-and-time.md),
[tech §3.10](../spec/technical/03-time.md); `jess/commands/zones.py`, `jess/commands/trips/`; migration 0133). On
screen: the cards in the Inbox only.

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

`trips`: its place, time zone, start, end (none: until you are back), base address, project, and `home_time`, for one on
which you keep home's time. `trip_events` has its events of your calendars, each the way there (`goes`), a stay
(`stays`) or the way back (`returns`), with its times.

- **Its project** is the one given. Else, for a trip found in your calendar, the open project with the place in its
  title, when there is one alone that no trip has. Else a new one, named after the place. Removing a trip leaves its
  project.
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

## Not yet

What a trip changes in the plan (travel days, items tied to home, ways to travel, the base address), and its screens.

## Tests

`tests/test_zones.py` (each day once and in order, over trips both ways and clock changes, as a property),
`tests/test_trips.py` (what moves and what stays, undo, nothing twice, the database's clock, the device),
`tests/test_trips_found.py` (what is a trip, one card, a flight that moves, a trip that is off),
`tests/test_trips_security.py` (an invitation that names a far place), and a bank's hours on a trip in
`tests/test_can_happen.py`.
