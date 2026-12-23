# Connecting Google accounts: research for Jess

Researched 2026-12-16 from documentation only: no Google project was created and no account was used. It covers the "Google setup spike" of [M0](../plan/00-implementation-plan.md) as far as documents can, for [tech §5.1](../spec/technical/05-connectors.md) and [tech §1.5 and §1.9](../spec/technical/01-backbone.md).

**Every source was read on 2026-12-16.** Each claim is marked:

- **[documented]**: stated by Google, Tailscale or another primary source.
- **[reported]**: stated by third parties; not confirmed by a primary source.
- **[inferred]**: our reading of documented facts; not stated anywhere.
- **[unknown]**: no source found.

## Short answers

1. **Drafts without sending: yes, on paper.** `gmail.drafts.create` is in Google's live API definition and accepted for `drafts.create`, not for any send method **[documented]**. It only creates: no list, read, update or delete. Google's scope guide doesn't list it yet, so its sensitivity class is **[unknown]** officially and "sensitive" **[reported]**. Pair it with `gmail.messages.readonly` or `gmail.readonly`. No report of a live token creating a draft and being refused a send was found. The fallback, `gmail.compose`, can send.
2. **One External app for several personal accounts: yes** **[documented]**. Up to 100 accounts, with a warning screen and no verification for personal use. There is also a newer **Personal** user type with no warning and no cap, but it works only for the one account that created it.
3. **7-day expiry applies only to External apps in "Testing"** **[documented]**. Use "In production" (unverified) for an External app, or a Personal or Internal app. Tokens can still die for other reasons, notably a password change when the token has Gmail scopes.
4. **A `ts.net` redirect address meets every published rule** **[inferred]**, and guides register one **[reported]**. No source confirms the exact tailnet-only case end to end. Google doesn't say the address must be publicly reachable. The device flow is not a fallback: it doesn't allow Gmail, Calendar or Contacts scopes **[documented]**.
5. **Internal apps are exempt from verification, the warning and the user cap** **[documented]**, and the 7-day rule is written for External apps in Testing only. A Workspace admin can still block the app, or restrict Gmail, Calendar or Drive to trusted apps.
6. **Narrowest scopes** are in the [table below](#6-narrowest-scopes-for-calendar-drive-and-contacts). Two don't fit §5.1 cleanly: no Calendar scope means "main calendar only", and `drive.file` doesn't appear to cover the contents of a shared folder.

**Two findings outside the questions need a decision before M4:**

- **Google's new terms for AI tools** (settled by D66: REST). From 2027-02-01, AI agents must reach Workspace data through Google's MCP servers or CLI, not the REST APIs §5.1 assumes. How this applies to Jess is unclear: see [section 7](#7-new-google-terms-for-ai-tools).
- **Calendar write access can send email.** Creating an event with guests notifies non-Google guests by default, so a token that can't send mail can still send data out: see [section 6](#6-narrowest-scopes-for-calendar-drive-and-contacts).

## 1. Drafting without sending

### Status of `gmail.drafts.create`

Google's own sources disagree:

| Source | Lists it? | Page date |
|---|---|---|
| [Gmail discovery document](https://gmail.googleapis.com/$discovery/rest?version=v1) (the live machine-readable API definition) | Yes, "Compose new draft emails", accepted by `drafts.create` | revision 20261214 |
| [Gmail MCP `create_draft` reference](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/create_draft) | Yes | 2026-11-24 |
| [Gmail MCP server metadata](https://gmailmcp.googleapis.com/.well-known/oauth-protected-resource/mcp/v1) | Yes | live |
| [Gmail scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes) | **No** | 2026-09-10 |
| [`drafts.create` REST reference](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.drafts/create) | **No**: full access, `gmail.modify`, `gmail.compose` | 2026-04-15 |
| [Gmail release notes](https://developers.google.com/workspace/gmail/release-notes) | **No announcement found** | 2026-09-03 footer, entries to December 2026 |

The pages that omit it are older. In Google's Python client the scope is absent from the cached definition of [revision 20261005](https://github.com/googleapis/google-api-python-client/blob/6ee20fa2fb4f621bd551ebe305936a70a1184492/googleapiclient/discovery_cache/documents/gmail.v1.json) and present in [revision 20261106](https://github.com/googleapis/google-api-python-client/blob/354d888f9a923f5317ba81a2eba16c43a037c65b/googleapiclient/discovery_cache/documents/gmail.v1.json), alongside other narrow scopes. So the console sighting was real, and the public guide is behind **[inferred]**.

One project reported in August 2026 that Google's authorize endpoint accepts the scope while rejecting an invented one, and that the console's scope picker lists it. It still recommended a live check of the API call ([onyx PR 13928](https://github.com/onyx-dot-app/onyx/pull/13928)) **[reported]**.

### What each scope permits

From the [discovery document](https://gmail.googleapis.com/$discovery/rest?version=v1) **[documented]**:

| Scope | Create draft | List, read drafts | Update, delete draft | `drafts.send` | `messages.send` |
|---|---|---|---|---|---|
| `gmail.drafts.create` | yes | no | no | no | no |
| `gmail.drafts.readonly` | no | yes | no | no | no |
| `gmail.drafts` | yes | yes | yes | no (see below) | no |
| `gmail.compose` | yes | yes | yes | **yes** | **yes** |
| `gmail.modify` | yes | yes | yes | **yes** | **yes** |
| `gmail.send` | no | no | no | no | **yes** |
| `gmail.send.self` ("Send email to yourself") | no | no | no | no | **yes** |
| `gmail.readonly` | no | yes | no | no | no |

- **Conflict on `gmail.drafts`:** its description says "Read, compose, **send**, update, and permanently delete your draft emails", but no send method lists it. The [MCP `send_message` reference](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/send_message) doesn't accept it either. Treat it as able to send until probed.
- **Consequence of create-only:** Jess can't revise or delete its own draft. A new version means a second draft, and you delete the old one. Doing better needs `gmail.drafts`.

### Sensitivity class

- **[unknown]** officially: the scope is missing from the [scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes) and from the [restricted list](https://support.google.com/cloud/answer/13464325). Both omit all the new scopes, so absence proves nothing.
- **[reported]** as sensitive, with `gmail.drafts` and `gmail.messages.readonly` restricted and `gmail.messages.modify` sensitive ([houston-hub PR 144](https://github.com/aibakery/houston-hub/pull/144)).
- The class matters little to Jess: the paired read scope is restricted either way, and personal and internal use are exempt from verification (sections 2 and 5).

### Read scope to pair with it

| Option | Covers | Doesn't cover |
|---|---|---|
| `gmail.messages.readonly` | messages, threads, attachments, history | `getProfile`, labels, settings; also missing from the scope guide |
| `gmail.readonly` | the same, plus `getProfile`, labels, drafts and settings | nothing §5.1 needs to read |

Source: [discovery document](https://gmail.googleapis.com/$discovery/rest?version=v1) **[documented]**. Neither can send.

- **`gmail.readonly` is the safer start**, because it is fully documented. The narrow one saves access to settings and filters, which is a small gain.
- **Labels:** `gmail.labels` (non-sensitive, per the [scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes)) creates and edits labels such as "Jess: manage". *Applying* a label to a message needs `gmail.messages.modify`, which can't send, or `gmail.modify`, which can.

So the default set is **`gmail.readonly` + `gmail.labels` + `gmail.drafts.create`**, plus `gmail.messages.modify` only if Jess must apply labels itself.

### If it turns out not to work

`gmail.compose` is the narrowest well-documented scope that creates drafts. It is restricted, and described as "Manage drafts and **send** emails" ([scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes)) **[documented]**. The broker's block in §1.5 would then be the only barrier.

### A send probe that can't send

No Google page describes one, so this design is **[inferred]**. It has three parts:

1. **Read the granted scopes.** The token response has a `scope` field listing what was granted ([OAuth web server guide](https://developers.google.com/identity/protocols/oauth2/web-server)). Fail if it includes full access (`https://mail.google.com/`), `gmail.modify`, `gmail.compose`, `gmail.send`, `gmail.send.self`, or any Gmail scope Jess doesn't know.
2. **Call `drafts.send` with a draft id that doesn't exist.** There is no draft to send.
3. **Call `messages.send` with an empty body.** There is no message and no recipient. This second call is needed because a token with only `gmail.send` would pass step 2.

| Response | Meaning |
|---|---|
| 403 with reason `ACCESS_TOKEN_SCOPE_INSUFFICIENT` | That method is refused for lack of scope: the result we want |
| 400 or 404 | The scope check passed and only the content was wrong: **the token can send** |
| Any other 403 (admin policy, quota), 401, 429, 5xx | Proves nothing: report "not verified" |

- The reason string is Google's standard one ([error_reason.proto](https://github.com/googleapis/googleapis/blob/master/google/api/error_reason.proto)) **[documented]**. That Gmail returns it, and checks scopes before content, is **[unknown]**: Gmail's [error guide](https://developers.google.com/workspace/gmail/api/guides/handle-errors) doesn't mention it. Manual test A settles it with a positive control.
- Never probe with a real draft or a real recipient, not even your own address.

## 2. One External app for several personal accounts

**Yes [documented].** An External app is "available to any user with a Google Account" ([Manage App Audience](https://support.google.com/cloud/answer/15549945)).

| | External, Testing | External, In production, unverified | Personal |
|---|---|---|---|
| Accounts | Up to 100 listed test users | 100 new users over the project's lifetime; can't be reset | Only the account that created the app |
| Warning screen | Tester warning | "Unverified app", can be clicked through | None |
| 7-day expiry | **Yes** | No | No |
| Verification | No | Not for personal use | No |
| Can change type later | Yes | Yes | No, the choice is permanent |

Sources: [Manage App Audience](https://support.google.com/cloud/answer/15549945), [When is verification not needed](https://support.google.com/cloud/answer/13464323).

- **Personal-use exemption [documented]:** no review is needed "if you are the only user of your app or if your app is used by only a few users, all of whom are known personally to you" ([restricted scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification)).
- **Security assessment [documented]:** it is part of restricted-scope verification, for apps that don't qualify for an exception (same page). **Conflict:** the [Gmail scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes) says flatly that storing restricted data on servers requires an assessment, with no mention of exceptions. We read the verification page as the controlling one, since it defines them **[inferred]**.
- **Advanced Protection [documented]:** accounts enrolled in it let "only verified third-party apps" reach sensitive data ([help page](https://support.google.com/accounts/answer/7539956)), so an unverified External app will probably fail there. Whether a Personal app works is **[unknown]**.

### Personal user type

Google has a one-step page that creates the project and OAuth client together, web clients with redirect addresses included ([setup guide](https://support.google.com/cloud/answer/15544987)) **[documented]**. Another account gets a `client_user_mismatch` error, even if it is a project owner.

One project reports a live run on a consumer account in November 2026: Gmail read-only consent worked with no warning. It also found that revoking one token signs out every client in the same project ([gogcli PR 1360](https://github.com/openclaw/gogcli/pull/1360)) **[reported]**. That run used a desktop client, not a web one.

**For several personal accounts there are two workable shapes:**

| | One External app, In production | One Personal app per account |
|---|---|---|
| Setup | Longer once, then one sign-in per account | Short, but repeated while signed in as each account |
| Warning screen | Each account clicks through | None |
| If a client or project is lost | Every personal account stops | One account stops |
| Stored secrets | One client | One client per account |
| Evidence | Long established | New; one live report found |

## 3. Refresh token expiry

| Cause | Applies to | Source |
|---|---|---|
| 7 days after consent | External app in **Testing** asking for more than name, email and profile | [OAuth 2.0 guide](https://developers.google.com/identity/protocols/oauth2) |
| You revoke access | all | same |
| Not used for six months | all | same |
| **Password change**, when the token has Gmail scopes | all mail connections | same |
| More than 100 live tokens per account per client: the oldest dies without warning | repeated reconnects | same |
| A larger, unpublished limit per account across all clients | mostly developers | same |
| Time-based access chosen at consent | only where Google offers it | same |
| Admin sets a requested service to Restricted (`admin_policy_enforced`) | Workspace | same |
| Session length set by an admin (1 to 24 hours) | Only apps asking for **Google Cloud** scopes, which Jess doesn't need | [session control](https://knowledge.workspace.google.com/admin/security/set-session-length-for-google-cloud-services) |
| OAuth client unused for six months is deleted | all | [Manage OAuth Clients](https://support.google.com/cloud/answer/15549257) |

All **[documented]**.

- **In production but unverified:** the 7-day rule names only "Testing". Google's Ads API guide says to switch to In production "to avoid the refresh token expiring in 7 days" ([common errors](https://developers.google.com/google-ads/api/docs/get-started/common-errors)) **[documented]**. **Conflict:** the [Nest guide](https://developers.google.com/nest/device-access/reference/errors/authorization) says the client must be "approved and put into production". We follow the general guide, which defines the rule and which the Nest page links to. Test D checks it.
- **Existing tokens:** whether one issued in Testing survives the switch is **[unknown]**; third-party guides say to sign in again after publishing **[reported]**. Publish first, then connect.
- **Setting to use:** Internal for Workspace accounts; for personal accounts, External **In production**, or Personal.
- **What Jess must handle anyway:** treat `invalid_grant` as "reconnect needed", and say that a password change is a common reason.

## 4. Redirect to a tailnet address

### Google's rules against `https://<machine>.<tailnet>.ts.net/...`

| Rule | Result | Source |
|---|---|---|
| HTTPS required, except localhost | Pass, with Tailscale certificates | [validation rules](https://developers.google.com/identity/protocols/oauth2/web-server#uri-validation) |
| Host can't be a raw IP address | Pass: it is a name | same |
| Top-level domain must be on the public suffix list | Pass: `net` is, and so is `ts.net` itself | [public suffix list](https://publicsuffix.org/list/public_suffix_list.dat) |
| No wildcard, fragment, user info or path traversal | Pass, if registered as one exact address | validation rules |
| Must match the registered address exactly | Jess must build it from a configured address, not from the incoming request | [Manage OAuth Clients](https://support.google.com/cloud/answer/15549257) |

- **Public reachability:** no rule found requires it. The browser follows the redirect, so only the browser's device must reach the address, which means being on the tailnet **[inferred]**. The closest text is that Google "may reject OAuth requests that don't originate from or resolve to a secure context" ([OAuth policies](https://developers.google.com/identity/protocols/oauth2/policies)).
- **Authorized domain:** domains used in a project must be registered as authorized domains, at the "top private domain" level ([branding guide](https://support.google.com/cloud/answer/15549049)) **[documented]**. Since `ts.net` is a public suffix, that level is `<tailnet>.ts.net` **[inferred]**. Whether a Personal app asks for it is **[unknown]**.
- **Ownership:** proof of domain ownership is asked for in verification, which Jess doesn't go through **[documented]**. Google's policy also says to use only domains you own or are "authorized to use" ([OAuth policies](https://developers.google.com/identity/protocols/oauth2/policies)). Your own tailnet name plausibly qualifies, but Google doesn't address this case **[unknown]**.
- **Evidence that it works:** an [Immich guide](https://github.com/coppiman11/immich-tailscale-funnel-oauth-guide) registers `ts.net` redirect addresses for Google sign-in, but on a publicly reachable Funnel address **[reported]**. Several other projects list "does Google accept `ts.net`?" as unchecked, for example [adjutant PR 136](https://github.com/MarimerLLC/adjutant/pull/136). No report of a refusal was found.

### Tailscale side

- HTTPS needs MagicDNS and HTTPS certificates turned on in the admin console. Certificates come from Let's Encrypt and last 90 days ([HTTPS certificates](https://tailscale.com/docs/how-to/set-up-https-certificates)) **[documented]**.
- **The machine name becomes public** in certificate transparency logs, with the tailnet name (same page) **[documented]**. Setup should suggest a neutral machine name.
- [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) publishes to the tailnet only, which is all the redirect needs **[inferred]**. Funnel would work too, but exposes the address to the internet.

### Fallbacks

| Fallback | Works? | Notes |
|---|---|---|
| `http://localhost` redirect on the web client, then paste the failed page's address into Jess | Likely **[inferred]** | Localhost is exempt from the HTTPS rule. The page fails to load, but the address bar holds the code. Jess must check `state` and use PKCE |
| Desktop client with a loopback redirect | Documented | "Will continue to be supported" for desktop apps ([loopback guide](https://developers.google.com/identity/protocols/oauth2/resources/loopback-migration)). Needs a helper on your computer, or the same paste step |
| Own domain pointing at the tailnet address | Passes the same rules **[inferred]** | Needs a domain and a certificate |
| Device flow | **No** | Only sign-in, `drive.file`, `drive.appdata` and YouTube scopes are allowed ([allowed scopes](https://developers.google.com/identity/protocols/oauth2/limited-input-device)) |
| Copy-a-code page (out-of-band) | **No** | No longer supported ([native app guide](https://developers.google.com/identity/protocols/oauth2/native-app)) |

## 5. Workspace: Internal apps

**Exempt [documented].** Internal apps skip verification, the warning and the 100-user cap. The project must belong to the organisation, and only its members can connect ([When is verification not needed](https://support.google.com/cloud/answer/13464323)). Publishing status doesn't apply to them ([Manage App Audience](https://support.google.com/cloud/answer/15549945)), and the 7-day rule covers only External apps in Testing.

**What an admin can block [documented]**, from [Control which apps access Workspace data](https://knowledge.workspace.google.com/admin/apps/control-which-apps-access-google-workspace-data):

- **The app:** mark it Blocked, Limited, Specific Google data (only chosen scopes), or Trusted.
- **A service:** set Gmail, Calendar or Drive to Restricted, so only Trusted or Specific Google data apps get in. Doing this later **revokes the tokens** of untrusted apps.
- **High-risk scopes:** a predefined list that includes `gmail.readonly`, `gmail.compose`, `gmail.modify` and `gmail.send`. It doesn't include the new narrow scopes, so how an admin restriction treats them is **[unknown]**.
- **Internal apps are not automatically trusted:** an admin ticks "Trust internal apps", or trusts this one.
- **Unconfigured third-party apps:** allowed by default. This matters if someone connects a Workspace account through an External app instead.

An admin may also prevent members from creating Cloud projects; we didn't research that. If you aren't the admin, plan for one request: "trust this client ID".

## 6. Narrowest scopes for Calendar, Drive and Contacts

From the discovery documents for [Calendar](https://calendar-json.googleapis.com/$discovery/rest?version=v3), [Drive](https://www.googleapis.com/discovery/v1/apis/drive/v3/rest) and [People](https://people.googleapis.com/$discovery/rest?version=v1) **[documented]**:

| Need in §5.1 | Narrowest scope | Excess access |
|---|---|---|
| List every calendar | `calendar.calendarlist.readonly` | none |
| Read events on every calendar | `calendar.events.readonly` | none |
| Create the Jess calendar and write to it | `calendar.app.created` | none by its description; it covers calendars the app makes |
| Travel blocks on the main calendar | `calendar.events.owned` | **Write and delete on every calendar you own**: no scope covers only the main one |
| Files Jess creates | `drive.file` (non-sensitive) | none |
| Folders you share with Jess | none fits (see below) | `drive.readonly` reads the whole Drive |
| Contacts, read only | `contacts.readonly` | none; people you only emailed need `contacts.other.readonly` |

None of these Calendar or Contacts scopes is on Google's [restricted list](https://support.google.com/cloud/answer/13464325). The [Calendar scope page](https://developers.google.com/workspace/calendar/api/auth) gives no classes, and we didn't confirm them.

### Calendar

- **The main-calendar limit has to be enforced by the broker:** allow writes only to the Jess calendar and the main calendar, and on the main calendar only to events Jess created.
- **Alternative:** put travel blocks on the Jess calendar. `calendar.app.created` would then be the only write scope, and the token couldn't touch your own events. The cost is that travel no longer blocks booking links that read only the main calendar.
- **Events can email people [documented].** `events.insert` has a `sendUpdates` setting whose default, `externalOnly`, notifies guests outside Google Calendar ([discovery document](https://calendar-json.googleapis.com/$discovery/rest?version=v3)). The broker should refuse guests on events Jess writes, and set `sendUpdates=none`, unless there is a grant.

### Drive folders

- Google describes `drive.file` as files the app creates, or that you open or share with it through a file picker ([Drive scope guide](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)). It doesn't say whether picking a folder covers what is inside **[documented gap]**.
- Two projects tested it in late 2026: the folder could be picked, but its contents didn't come back ([first](https://github.com/hualinh1012/personal-storage/issues/2), [second](https://github.com/shitikanth/calibre-cloud/issues/156)) **[reported]**. Both fell back to `drive.readonly`.
- **Options for M14:** pick files one by one with `drive.file`; accept `drive.readonly` (restricted, whole Drive) with a broker folder filter; or share the folder with a service account, which is closest to "like sharing with a colleague" but adds a long-lived key. We didn't research the third further.

### Consent can be partial

With several scopes, you can untick some at consent, and the app must check what was granted ([granular permissions](https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions)) **[documented]**. Jess should compare the granted list with what it asked for and name the missing feature.

## 7. New Google terms for AI tools

Found while checking question 1, and not covered by the spec. This is a reading of the text, not legal advice.

- **What it says [documented]:** the [Workspace AI Tools Addendum](https://workspace.google.com/terms/ai-tools) requires any tool that "is or is driven by an AI Agent, an AI Harness or an AI model" to use a Google MCP, where one is offered by Google for that access. It supplements the Google APIs terms. It also limits how long some derived technical data may be kept, and requires deleting user data obtained through the tool after disconnecting.
- **When:** 2027-02-01 ([usage tiers page](https://developers.google.com/workspace/guides/quota-usage-tiers)).
- **Enforcement on REST [documented]:** the same page says agents calling REST directly are "limited to Standard Tier quotas". It mentions no hard block, but the addendum lets Google restrict access for the misuse it lists.
- **Conflict:** the usage tiers page says "internal agentic use cases aren't required to use MCP". The addendum contains no such exception. The page's formal "internal-use exception" is for Workspace organisations with Internal apps; personal Gmail accounts aren't mentioned.
- **Does it cover Jess? [unknown].** Jess's calendar mirror and mail polling are plain code, but its drafts and triage are model-driven, and the addendum forbids structuring a tool to avoid the classification.
- **A possible fit [documented]:** Google's Gmail MCP server has a second endpoint, `/mcp/v1self`, whose [tool list](https://developers.google.com/workspace/gmail/api/reference/mcp) has drafts but no send, reply or forward. It needs an OAuth client marked "for an AI-powered agent" ([Gmail release notes](https://developers.google.com/workspace/gmail/release-notes)), and its Standard Tier is capped at 5,000 requests a day per project and product.

### What the MCP servers can and can't do [documented, read 2026-12-16]

- **Available:** the Gmail and Calendar servers left Developer Preview for general availability on 2026-11-24 ([Gmail](https://developers.google.com/workspace/gmail/release-notes), [Calendar](https://developers.google.com/workspace/calendar/release-notes)). The [setup guide](https://developers.google.com/workspace/guides/configure-mcp-servers) lists Drive and People as generally available too, and has a setup path for personal Google accounts.
- **No incremental sync:** no Gmail history id and no Calendar sync token. Calendar's [`list_events`](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/list_events.md.txt) reads a time range and can order by last modified, but not filter on it.
- **No attachments:** Google's own notes point to the REST `attachments.get` method for them.
- **No secondary calendar can be created:** no tool does it.
- **Guests:** `create_event` and `update_event` take a `notificationLevel` (NONE, EXTERNAL_ONLY, ALL). The default, ALL, emails the guests.
- **The terms' wording:** MCP is required "where" the tool "is or is driven by" an AI agent, harness or model. Plain code that syncs a calendar isn't addressed.

## 8. REST compared with the MCP servers (read 2026-12-23)

From documentation only; no server was called. It led to D66: REST only.

**The terms.** The [addendum](https://workspace.google.com/terms/ai-tools), last modified 2026-12-21, now requires a Google MCP also where a tool "systematically retrieves user data for indexing, embedding, or querying by an AI model" **[documented]**. That describes the calendar mirror **[inferred]**, so section 7's "plain code isn't addressed" no longer holds. The only exception is certified by a Workspace administrator. For REST, the [usage tiers page](https://developers.google.com/workspace/guides/quota-usage-tiers) documents one effect: standard quotas. No shutdown of REST was found. `gwscli` calls the same MCP servers, so it adds nothing they lack.

| Need | REST | MCP |
|---|---|---|
| Calendar changes | [Sync tokens](https://developers.google.com/workspace/calendar/api/guides/sync), deletions included; 410 asks for a full read | A [time range](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/list_events.md.txt) of up to 250 events a page, no filter on last change |
| Repeating events | `singleEvents` lists each date | Not stated |
| Safe writes | [`If-Match`](https://developers.google.com/workspace/calendar/api/guides/version-resources) with the event's etag | None |
| Marking Jess's events | [Private properties](https://developers.google.com/workspace/calendar/api/guides/extended-properties) | None |
| Calendar colours | [`backgroundColor`](https://developers.google.com/workspace/calendar/api/v3/reference/calendarList) | [None](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/list_calendars.md.txt) |
| New mail | [`history.list`](https://developers.google.com/workspace/gmail/api/guides/sync), records kept about a week or more | [Search by day](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/search_threads.md.txt), each [costing 10](https://developers.google.com/workspace/gmail/api/guides/quotas) of the daily 5,000 |
| Attachments | `attachments.get` | Name and type only |
| Limits | Calendar: [600 requests a minute per user](https://developers.google.com/workspace/calendar/api/guides/quota). Gmail: 6,000 units a minute per user, a `history.list` costing 2 | 5,000 requests a day per project and product |

The MCP servers also refuse any OAuth client not marked "Use this client for an AI-powered agent" ([release notes](https://developers.google.com/workspace/calendar/release-notes)). Jess's clients don't need it.

## 9. Results of the tests by hand (2026-12-23)

Run on one personal account with a new Personal app, and one Workspace account with an Internal app. Web clients, redirecting to a `ts.net` address through Tailscale Serve, Funnel off.

| Test | Result |
|---|---|
| A. Drafts only | **Passed on both.** The console lists `gmail.drafts.create` as sensitive. It creates a draft; `drafts.send` and `messages.send` both answer 403 `ACCESS_TOKEN_SCOPE_INSUFFICIENT`. The positive control, `gmail.compose` on the Workspace account, answers 404 and 400, so the probe tells them apart |
| B. Tailnet redirect | **Passed on both.** The address was accepted and the exchange returned a refresh token |
| C. Personal app | **Passed**, with a web client and every permission of the test set. Several accounts on one External app weren't tested: publishing one asks for a homepage and a privacy policy |
| D. Expiry | **Passed for Internal**, on an existing app signed in for more than 8 days. An External app in Testing kept losing its sign-in. The Personal app is to be checked from 2027-01-01 |
| E. Workspace | **Passed**, with no admin step in that organisation |

- **Calendar and contacts:** with `calendar.calendarlist.readonly`, `calendar.events.readonly`, `calendar.app.created`, `calendar.events.owned` and `contacts.readonly`, both accounts listed their calendars with colours, read contacts, and created a calendar, wrote an event in it and deleted it.
- **APIs switched off:** calls answer 403 `SERVICE_DISABLED` until each API is enabled in the project. Scopes are checked first: the send probe gave the same answer with the Gmail API off.
- **Wrong account:** a personal account on the Internal app gets `org_internal`.

## The tests

Done, except the last check of D: results in section 9.

Use a throwaway Google account where possible, and never a real recipient. Tests A to C fit in one session.

### A. Drafts-only token (decides the default mail scopes)

1. Create a Google Cloud project with the Gmail API enabled, and an External app. Add `gmail.readonly` and `gmail.drafts.create` on the Data Access page, **noting which group the console puts `gmail.drafts.create` in**.
   - Listed: this is its official class. Not listed: use the fallback, `gmail.compose`.
2. Connect with those two scopes and call `drafts.create` with a test message.
   - Success: the scope works. `invalid_scope` or 403: use the fallback.
3. With the same token, run probe calls 2 and 3 from [section 1](#a-send-probe-that-cant-send).
   - Both 403 with `ACCESS_TOKEN_SCOPE_INSUFFICIENT`: the token can't send.
   - 400 or 404: it can send, or Gmail checks content first. Step 4 tells which.
4. **Positive control:** repeat step 3 with a `gmail.compose` token.
   - 400 or 404: the probe tells the two tokens apart, so it can ship.
   - 403 as well: the probe proves nothing; rely on the granted scope list.
5. Optional: repeat step 3 with `gmail.drafts`. Both 403 means Jess can use it to revise drafts safely.

### B. Tailnet redirect (decides the sign-in flow)

1. On a web client, register `https://<machine>.<tailnet>.ts.net/oauth/google/callback`, adding `<tailnet>.ts.net` as an authorized domain if asked.
   - Saved: the rules accept it. Refused: note the message and use the localhost paste fallback.
2. With Tailscale Serve on and **Funnel off**, sign in from a device on the tailnet.
   - The browser lands on the callback with a code, and the exchange returns a refresh token: public reachability isn't needed.
   - An error on Google's page: the fallback is needed.

### C. Several accounts, and Personal apps (decides the app type)

1. Publish the External app, then connect two personal accounts.
   - Both connect after the warning: one app is enough.
2. Create a Personal app from the same account as a **web** client with the `ts.net` redirect, then connect it with the test A scopes.
   - No warning and the sign-in works: Personal apps are a real option.
   - The redirect or a scope is refused: stay with External.

### D. Expiry (start early; takes 8 days)

1. Leave the published app from test C connected, and refresh its token after day 8.
   - Works: In production has no 7-day limit. `invalid_grant`: look for another cause in [section 3](#3-refresh-token-expiry) before concluding otherwise.

### E. Workspace (needs an admin, or their help)

1. Create an Internal app in the organisation's project and connect one member with the test A scopes.
   - Works: no admin step is needed there.
   - `admin_policy_enforced` or "app blocked": ask the admin to trust the client ID, then retry. Setup must then include that step.

## Suggested spec changes

Proposals only; nothing has been changed.

1. **[tech §5.1](../spec/technical/05-connectors.md), mail scopes:** name the default set (`gmail.readonly`, `gmail.labels`, `gmail.drafts.create`), with `gmail.compose` as the stated fallback. Replace the "to verify" text once test A is done.
2. **[tech §5.1](../spec/technical/05-connectors.md), OAuth clients:** state that External apps must be "In production" before connecting. Decide between one External app and one Personal app per account (section 2). Add "ask the admin to trust the client ID" to the Workspace setup.
3. **[tech §1.5](../spec/technical/01-backbone.md), send probe:** define it as the granted scope list plus the two calls, with three results: *can't send*, *can send*, *not verified*.
4. **[tech §1.5](../spec/technical/01-backbone.md) and [§5.1](../spec/technical/05-connectors.md), calendar as a way out:** treat guests and guest notifications on an event as an effect that needs a grant. Have the broker allow writes only to the two permitted calendars.
5. **[tech §5.1](../spec/technical/05-connectors.md), travel blocks:** decide between the main calendar (broader write scope) and the Jess calendar (narrowest token).
6. **[tech §5.1](../spec/technical/05-connectors.md), Drive:** "folders you share with it" needs a chosen method, since `drive.file` doesn't seem to cover it. It can wait for M14.
7. **[tech §1.9](../spec/technical/01-backbone.md), redirects:** name the localhost paste flow as the fallback, and note that the device flow is ruled out. Note that the machine name becomes public.
8. **A decision on REST or Google's MCP servers** in [decisions.md](../spec/decisions.md) before M4 starts, given section 7. It affects §5.1's "built in, not MCP".
9. **[The plan](../plan/00-implementation-plan.md), M0 spike:** reduce it to tests A to E.
