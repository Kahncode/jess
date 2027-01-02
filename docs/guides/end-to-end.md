# End-to-end journeys

A part of the [front-end guide](frontend.md).

## What a journey is

A journey is what a person does, on the real stack: the image, PostgreSQL, the worker and `secrets`, against a fake
Google, OpenRouter and push service. `uv run scripts/e2e.py` starts a stack of its own, runs every journey on a computer
and on a phone, and removes it (Linux or macOS, Docker); `-- --project desktop task` runs one file on one of them, and
`--keep` leaves the stack up at <http://localhost:18080>. The Nightly workflow runs them each night, and by hand from
Actions, split over four jobs with a stack each (`-- --shard 1/4`); it isn't part of `ci-ok`.

A journey costs seconds each night: write one for a milestone's main flow, and leave the cases to the screens' own
[tests](frontend.md#tests).

## Writing one

1. Add `web/e2e/<what you do>.spec.ts`, and import `test` and `expect` from `./journey`, never from Playwright: each
   journey then starts from a Jess just installed, a fake Google and a fake OpenRouter just started, so it passes alone
   and in any order.
2. Take `jess`, a page signed in, the onboarding behind it; or `page`, the same browser before anything is set up. Both
   have a virtual passkey device. `test.use({ met: … })` leaves out steps of `STEPS`, which `jess` then finds on the
   Inbox as a step a release added.
3. Find things as a person does, by role and name, and expect what the screen shows: Playwright waits for it.
   - After a save, expect what only the saved screen has, and never the words alone: the field you typed in has them
     too, and leaving before the answer cuts the save short.
   - Find a reply in a chat by `getByRole("paragraph")`: the list of chats has its last words too.
   - Never sleep, and never wait for what the worker raises by itself, such as the recovery kit's card: it checks every
     15 seconds or more, and an expectation waits 10.
   - Where the phone's screen differs, ask `project.name`.
   - Answer a card with `answerCard(button)`: a card that asks for a yes ignores presses for a moment after it takes the
     place of an answered one, so it presses until the card leaves.
4. For what the journey needs but isn't about, call the API with `write(jess, method, path, body)` and
   `read(jess, path)`. `openWeek(jess)` opens the Week.
5. Take `google` to change what is there: `putEvent`, `moveEvent`, `putContact`, `putPlace`, `addAccount`
   (`connect(jess, account)` of `web/e2e/connect.ts` then signs in to it, and `connectAndTest` also waits for its test
   and its Jess calendar), or what goes wrong with `switch({ switched_off: ["calendar"] })` (or `people`, `gmail`),
   `switch({ unreachable: [id] })`, `endSignIn()` and `expireSyncTokens()` (`web/e2e/google.ts`).
   - Its first account is the recorded one (`tests/recordings/google/`).
   - `events(calendar)` gives what a calendar holds there: check a plan against it, not only against the screen.
   - For mail, `connect(jess, account, { on: true, send: true })` also asks for the mailbox,
     `receiveEmail({ sender, subject, text })` has an email arrive, and `drafts()` and `sent()` give what Gmail holds.
     `ageEmails(days)` makes all of them older.
   - An email there before the account is connected is read and sorted right away; one that comes later waits for the
     next read, 90 seconds after the last.
   - `web/e2e/letters.ts` has the steps the journeys about mail share: `emailArrives` for an email read and sorted,
     `openCard` on either screen, and `readMail(jess, connection)` to have the mailbox read now.
   - To let days go by with no answer, call its `passDays(google, days)`: Jess's clock is real, so the emails get older
     instead, in Gmail and in what Jess keeps of them. What Jess only looks at while recent, such as whether an email
     you sent asks for something (3 days), comes before that.
   - `web/e2e/mail.spec.ts` and `web/e2e/email-thread.spec.ts` are the examples. Everything in it is invented.
6. For the plan, start from `planningDesk(jess, google)` of `web/e2e/planning.ts`: an account with its Jess calendar,
   and hours that begin next Monday, so the plan is the same whichever day the journey runs.
   - It pauses the daily check of the plan, which the worker otherwise tries by itself within seconds of the first plan.
   - `replan(jess)` presses Replan and waits for the plan; give any other expectation that waits for one `PLANNED`, a
     longer timeout.
   - `nextWeek(day, time)` gives a moment of that week: a journey's own dates are in the browser's time zone, which
     `playwright.config.ts` sets for both.
   - Change something in Google right before Replan: the worker reads an account again 90 seconds after its last read,
     and would then move a block by itself.
   - To let time pass, set the browser's clock (`jess.clock.install`); Jess's own stays, and for mail `passDays` ages
     the past (point 5).
7. For what calls a model, take `models` (`web/e2e/models.ts`): `setUp(jess)` saves the key and picks the models, and
   `next({ calls: "plan_replan" }, { says: "Your week is planned." })` gives what the next calls answer, in order. The
   tools it calls are Jess's own and really run.
   - A reply with `held` begins, then waits for `release()`: use it to look at Jess while it replies.
   - `wasTold("3,150")` says whether a model was given these words to read, such as a page of the Brain.
   - A call you gave no answer for fails. `web/e2e/chat.spec.ts` is the example.
   - An effect that reaches someone else without a card, because a rule allows it, first asks the safety checker: give
     its answer, a `final_result`, between the tool's call and the reply, as `web/e2e/effects.spec.ts` does.
   - An email or a message to an address you never confirmed asks one more, after its text is written: whether the
     address fits the person (`name_fits`, `company_fits`). Without its answer, it takes the next one given.
   - What a model writes for the script library is really checked and run, in the sandbox: `web/e2e/library.ts` has a
     script to start from (`keepEggs`), `ask` for a question in a new chat, and `CHECKED`, the longer timeout for what
     waits for the checks. `web/e2e/scripts.spec.ts` and `web/e2e/routine.spec.ts` are the examples.
   - The browser's microphone is a fake one that beeps: `hears("Call the plumber")` gives what the next recording says,
     then the tool `final_result` what is found in it, as in `web/e2e/note.spec.ts`.

## When one fails

A journey that fails leaves its trace, its screenshot and the containers' logs in `web/test-results/`, and a report in
`web/playwright-report/`; the workflow keeps each job's as `failed-journeys-<shard>`. Open a trace with
`pnpm --dir web exec playwright show-trace <trace.zip>`. Nothing is tried again: a journey that fails once is fixed at
its cause.

## The fake services

### The fake Google

**The fake Google** (`tests/fake_google/`) answers the sign-in, the tokens, the calendar list, events (pages, sync
tokens and their 410, etags, writes), contacts and their search, mail with its history, labels (put on emails and taken
off too), drafts and sending, files in Drive with their search, changes, sharing, revisions and comments, and
Google Maps.

- A journey has an email arrive with `POST /control/accounts/{account}/emails`, and reads the drafts at
  `/control/accounts/{account}/drafts` and what was sent at `/control/accounts/{account}/sent`.
  `PUT /control/accounts/{account}/files/{file}` puts a file or a folder in its Drive.
- A new call to Google is added there with the rule Google applies to it, checked in `tests/test_fake_google.py`: a fake
  that forgives more than Google hides the bug.
- As Google does, it answers 204 with no body when it has none of the `fields` asked for.
- It doesn't expand repeating events: a journey gives each time as an event, with `recurringEventId`.
- `secrets` uses it only where `app_environment` is `test` ([as built](../as-built/stack.md#end-to-end-stack)).

### The fake OpenRouter

**The fake OpenRouter** (`tests/fake_openrouter_server.py`) serves the one of the app's own tests
(`tests/fake_openrouter.py`): the key's test, the models with their prices, streamed replies, what is said in
recordings, and the sound of what is read aloud. `secrets` uses it under the same condition.

### The fake push service

**The fake push service** (`tests/fake_push_server.py`, at `JESS_E2E_PUSH`) stands for the browsers' own.
`POST /control/devices` with the key of `GET /api/push` makes a device and gives the subscription to add;
`GET /control/devices/{id}/messages` reads what reached it, decrypted; `DELETE /control/devices/{id}` makes it gone.

A journey uses it through `Push` (`web/e2e/push.ts`): `Push.in` gives this browser one of its devices, `messages` what
reached it, and `press` hands one to the service worker and presses it.

- Close the app (`about:blank`) before setting what is to be pushed, with `writeClosed` of `web/e2e/journey.ts`: while
  it is in front, nothing is.
- It needs `test.use({ channel: "chromium" })`: the headless shell refuses notifications.
