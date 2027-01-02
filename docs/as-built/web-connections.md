# Connections, as built

The accounts, apps and agents Jess works with, in Settings. Part of the [front end](frontend.md).

## Connections

`web/src/routes/settings/connections.tsx`, from `setup-connections.js` and `setup-0-google.js` (features §18b, tech
§5.1, §6.1).

- The accounts by space (`connections-list.tsx`), each with how it is (Working, Failed, Ends Friday, Not finished).
- The open one (`account-pane.tsx`) has its address, what Jess may use, its calendars in Google's colors, what Jess may
  do in [its mail](#mail-of-an-account).
  - What it sees in [Drive](drive.md), whose Change opens the page "What I see in Drive" (`drive-page.tsx`,
    `drive-folders.tsx`, from `setup-home-route.js`; `?drive=true`).
  - What Google was asked for, a link to what Jess can do there without asking, Test again, and why it can't be read
    with what fixes it.
- Reconnect is one hook everywhere, `use-reconnect.ts` (here, the Week, the Inbox, Automations and the checklist):
  straight to Google when a sign-in is what is missing, to the app's [guide](#connecting-google) when Google refuses its
  client ID or secret, another read now otherwise.
  - Back from Google, `?reconnected=` asks Jess once to catch up (`account-back.tsx`): the Jess calendar found, made or
    asked for, how many events changed, whether planning goes on or what it waits for, or what is still wrong;
    `?sign_in=` says on the account why the sign-in was refused, such as another account.
- An account never read yet opens where its connecting stands instead (`settingUp`,
  [Connecting Google](#connecting-google)).
- Remove (`account-remove.tsx`) says what goes and what stays, and has no Undo.
- `?open=` takes an account, a service, or a secret, whose account or service then opens.
- Add a connection has one field for any app, and the guides of [Google](#connecting-google) and
  [Google Maps](#the-google-maps-key).
- Not yet: the parts of an account for guests and files.

### Keys and logins

- Under the connections (`secret-pane.tsx`), the secrets of no connection, as a list beside the open one: what it is
  for, saved, last used, where it goes, when it stops working if known, Replace and Delete.
- Replace opens a secure field, or for the backup bucket's key and the Google Maps key, their setup; the Inbox's card
  about a secret that expires opens it too.
- While the vault lost keys, the reconnect checklist takes the page's place (`reconnect.tsx`, from
  `setup-reconnect.js`): each key to bring back, with Enter the key, which saves it and tries it (for the backup
  bucket's key and the Google Maps key, their setup, which tests them), those done, and the kit's command.
  - An account's sign-in is made again at Google from its line, and its app's two codes in the guide.
  - While the old vault is still there, closed, each gives `sudo jess new-vault` instead.

## Connecting Google

`web/src/routes/connect/`, from `setup-0-google.js`, the same in Settings (`connect-page.tsx`) and the onboarding
(`calendar-step.tsx`). The space, the kind of account and the guide, with its Mail section after step 3, then Sign in at
Google.

- The space follows the kind, by its name, until you choose another; the onboarding asks for it only when the kind
  doesn't tell, or another was chosen.
- Where it stands is in the address (`search.ts`), so a reload shows the same thing; the connection, its client ID and
  its secret are saved before leaving, so coming back later goes on from there.
- Google always sends the browser back to Settings, which goes on to the page the sign-in started from
  (`web/src/lib/leaving.ts`).
  - An account set up before comes back with `?reconnected=`, which only Settings has a page for: elsewhere it goes on
    as one just signed in.
- Back in Jess the test calls run (`use-checks.ts`): the calendars, the Jess calendar found or made, an event written
  there and removed, travel time, the mail, [Drive](drive.md#what-you-allow) and contacts.
- What is missing comes first, each with its fix (`found.ts`); when a calendar may be Jess's, it asks which; an
  organization's refusal gives the message for the admin (`blocked.tsx`).

## Mail of an account

`mail-section.tsx` in `web/src/routes/connect/`, from `setup-0-google-mail.js` (D141, D147, [as built](mail.md)): use
mail or not, send, label and archive, and turn on automatic replies, with reading and drafts always there with mail.

- In the guide it is on for a new account, with automatic replies, and sending and archiving off; left out, neither the
  guide nor the sign-in names Gmail.
- On a connected account (`account-mail.tsx`), turning something on opens Google for that permission, unless Google
  allows it already; turning it off only tells Jess, which stops at once.
- The test says each permission left unticked, that Gmail is switched off in the app, and whether the sign-in could
  send: with sending left off and a sign-in that could, the test and the account both say so, with Sign in again when
  that takes the permission away.
- An account connected before mail was there gets one Inbox card (the feature `mail` of `steps.ts`), whose Set it up
  opens the onboarding's step, with the same section for each account without mail; choosing mail for any account, on or
  off, counts as having seen it.
- **How far back to look for people** (`people-back.tsx`, D146) is asked under the test, in Settings and in the
  onboarding, and on the account in Connections, where it can be changed; only with mail on and allowed. None is chosen
  until you press one, then it says how far it got, and why when it stopped.

## Connecting an app by asking for it

From `setup-connect-app.js` (features §18b, tech §5.2, D179).

- **Add a connection** (`add-pane.tsx`, at `?open=add`) is one field, for a name, an address, a wish or another
  assistant's configuration, with the guides of Google and Google Maps under it.
- The browser tells a configuration by its braces: it may hold keys, so its text is read from the field when it is sent,
  is in no state, and goes to `/api/mcp/configurations` alone; one that is refused is said with its reason.
- Anything else goes to `/api/mcp/found`.
- **In a chat** (`web/src/routes/chats/connect-card.tsx`, from `daily-4-chats.js`): the card, with its facts, Not now,
  and the sign-in at its own site. One with a warning, a key or a package opens What I found in Settings instead: a key
  is never typed in a chat. The panel says whose it is, with "Change these". Once connected, the chat links to its
  tools.
- **In the Inbox** (`service-card.tsx`): the same proposal, and the cards of a service that ended or changed. Each opens
  in Connections and answers nothing; only Not now is an answer.
- **What searches the web** (`web-search.tsx`, in Tools and models): beside Jess and the model provider, each connection
  with a tool that only reads. With several, you pick which.

### What I found

`found-pane.tsx`, at `?found=<id>`: looked for, found or not, followed live, and read again every 3 seconds while it is
looked for, as a run that is stopped changes no row there.

- It shows the facts (`found-facts.tsx`, words in `found-words.ts`), what to look at first, each on a card with the
  warning's icon (another site, a site under 30 days old, one whose age I couldn't check, a company in between), its
  space and who writes in it.
- With a warning, the yes is "Connect anyway" and never the main button.
- The yes (`use-found.ts`) comes before anything of yours: then its sign-in at its own site, the key typed beside it, or
  the look for its version.

### A service's page

`service-pane.tsx`, the same for one on the web, one that runs on the server and an API: the one next step (`nextStep`
in `services-data.ts`), its test ("It works"), its address or what runs (`service-web.tsx`, `service-local.tsx`), what
an API offers before your yes (`service-api.tsx`), its keys (`service-keys.tsx`), its tools (`service-tools.tsx`), who
writes in it, and Remove.

- A service that takes only an app of yours asks for its two codes, and shows the address to give it. Its sign-in comes
  back at `?server=<id>`, with `sign_in` when it failed, and the page says why.
- While the vault lost keys, a service's page still opens by its address, in place of the reconnect checklist, since its
  key is entered there.
- The writes are in `use-service.ts`.

## Your other agents

[As built](agent-keys.md), from `setup-agents.js`, in Connections under the accounts, each with when its key was last
used.

- **Let another agent in** (`agent-new.tsx`, at `?open=new-agent`): its name, what it may do, where, its last day and
  the most it may cost a month.
  - **Talk to me** is off, and there only while Read is on: turning Read off turns it off.
  - The key is then shown once, in the configuration to copy, with the API's address (`agent-made.tsx`): it is in the
    page's state alone, so leaving forgets it.
- **Its page** (`agent-pane.tsx`): the same choices, each saved at once with Undo; New key and Remove, which ask first
  and have none; and Lately, where what it asked in a chat opens that chat, with All it did, which opens Activity on
  that agent alone (`/activity?agent=<id>`).
- Elsewhere: in the Inbox, the card of what one added (`web/src/routes/inbox/agent-card.tsx`), each thing with Skip and
  a link to its page, then one answer for all; on an item's page, who is working on it, until when, and See its work
  (`web/src/routes/projects/page/at-work.tsx`).
- Tests: `agents.test.tsx`, `agent-card.test.tsx`.

## The Google Maps key

`web/src/routes/settings/maps-key.tsx`, from `setup-0-google.js` (tech §5.1), at `/settings/connections?open=maps-key`:
its guide (`web/src/guides/maps.ts`), Check the key, then what works, or what is missing with the page of Google's that
fixes it. Not yet: its words about travel time (M5).

## Browse from home

[As built](home-route.md): `web/src/routes/settings/home-route.tsx`, from `setup-home-route.js`, at
`/settings/home-route`, reached from Tools and models and not in the list.

- Until the test passed, it is the guide (`home-route-guide.tsx`): the key, whose place then says Joining your tailnet,
  or that Jess is in it, with Use another key and Leave my tailnet; the computers that offer themselves, which show by
  themselves; then Test it.
- Turned on, it says which computer, whether it is on, when it was last used and the two addresses sites saw, with
  Change the computer and Go out from the server only.
- A computer that is off is said plainly, never as a failure.
- The card in the Inbox has what changes beside it (`web/src/routes/inbox/home-route-aside.tsx`), and Set it up opens
  this page.
