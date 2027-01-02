# Services

Any MCP server, on the web by its address or [in the sandbox](#in-the-sandbox) from its configuration, and
[any API](#an-api) from its description, with no code for any one of them (M14). The target:
[tech §5.2 and §5.8](../spec/technical/05-connectors.md),
[features §18b](../spec/features/07-security-and-connectors.md), [D179 and D182](../spec/decisions/d151-d200.md).
[Finding how a service connects](#finding-one) starts from what you ask. The screens:
[web-connections.md](web-connections.md#connecting-an-app-by-asking-for-it). Migrations 0094, 0102, 0104, 0121
(`links_only`) and 0127.

| Where | What |
| --- | --- |
| [jess_secrets/mcp/](../../jess_secrets/mcp/__init__.py) | in `secrets`: how a server signs in, its keys and tokens, and the check of each request |
| [shared/mcp_contract.py](../../shared/mcp_contract.py), [shared/tool_use.py](../../shared/tool_use.py) | what `jess` and `secrets` say to each other, and one exact use of a tool |
| [jess/commands/mcp/](../../jess/commands/mcp/__init__.py) | the servers, their tools as accepted, the client, the cards, a read and an action |
| [jess/commands/mcp/local/](../../jess/commands/mcp/local/__init__.py) | those that run in the sandbox: the configuration, the package, the process, the hosts |
| [jess/commands/mcp/finding/](../../jess/commands/mcp/finding/__init__.py), [jess/agents/finding_connections.py](../../jess/agents/finding_connections.py), [jess/tools/connections.py](../../jess/tools/connections.py) | what you asked to connect: looking it up, what code keeps of it, its card, your yes |
| [jess/commands/mcp/apis/](../../jess/commands/mcp/apis/__init__.py), [jess/agents/describing_apis.py](../../jess/agents/describing_apis.py) | an API: reading or drafting its description, the proposal, your yes, one use |
| [shared/api_contract.py](../../shared/api_contract.py), [shared/api_requests.py](../../shared/api_requests.py) | an API's operations, and how one with its arguments becomes a request |
| [jess/tools/services.py](../../jess/tools/services.py), [jess/tools/services_in_scripts.py](../../jess/tools/services_in_scripts.py) | the tools as a run gets them, and as a script does |
| [jess/api/mcp.py](../../jess/api/mcp.py), [jess/api/mcp_found.py](../../jess/api/mcp_found.py), [jess/api/mcp_local.py](../../jess/api/mcp_local.py), [jess/api/mcp_apis.py](../../jess/api/mcp_apis.py), [jess/api/oauth.py](../../jess/api/oauth.py) | `/api/mcp`, and `/oauth/callback`, where a service sends the browser back |

## Finding one

"Connect my X" is enough, in Settings (`POST /api/mcp/found`) or in a chat (`connections_find`). No service is named in
the code: `tests/test_finding_connections.py` searches it for names.

- **How it is looked for:** a [researcher](web-research.md) follows the [skill](skills.md) `connect`, your version when
  you changed it, and writes down each way as typed fields: a server's address, a package's command, or an API's
  documentation, the page that says so, the service's own site, the hosts, whether it is a gateway. The address of a
  server, given as it is, is asked directly, with no search and no model. In Settings the first way is shown; in a chat,
  up to five are compared and one is shown.
- **What code keeps** (`found.py`): only what is word for word on the page it names, and only a page that the researcher
  opened. An address that isn't there is refused, and the reason is said. A package's command is read as a pasted
  configuration is. The name of a key's variable and a host that no page has are left out.
- **What code adds:** how the server lets Jess in, asked by `secrets` with no key and no sign-in. The domains that
  aren't the page's own (`other_domains`), those registered in the last 30 days (`new_domains`) and those that couldn't
  be checked (`unchecked_domains`).
- **Your yes** (`POST /api/mcp/found/{id}/connect`) makes it a connection, with its space, whether only you write there,
  and another way to sign in if you chose one. It then goes on as any other: its sign-in, its key, the version of its
  package or the operations of its API. Nothing with a key or a sign-in is sent before.
- **Its card** (`mcp.found`, `connections_propose`) opens what was found, and connects nothing by itself. It is raised
  once for each address, or package with its arguments: one package can start many servers. One you pasted has a card of
  its own, whatever it shares with another, which closes when you remove the connection. After "Not now" it comes back
  only when you ask in a chat; any other run is told `proposed_before`. No sub-run proposes one.
- **What is kept:** a row of `found_connections` for each, which no command writes: `looking`, `found`, `nothing` with
  why, or `connected`. One that is `looking` while its run no longer goes, stopped or lost, is read as `nothing`. A
  chat's are in `connections` of the chat, and its state is `question` while a card waits.
- **A configuration pasted in a chat** (`pasted.py`) is taken out of the text by code before anything is stored, logged
  or read by a model.
  - Its keys go to the vault, a few words stand in its place, and each of its servers that can be connected has its
    card, in the space of the chat's first item or in your first one.
  - Unlike what a researcher finds, it is a connection from the start, which your yes finishes.
  - In a chat of [another agent](agent-keys.md#talking-to-jess), it is taken out the same way and connects nothing: its
    keys are kept nowhere. Only what is clearly one is taken: `mcpServers`, or a server with what starts a package, its
    `env`, its `headers` or its type. Other JSON and code stay as you wrote them. One that can't be read is refused with
    `not_a_configuration`, and nothing of the message is kept.
  - The field in Settings takes none: it goes to `POST /api/mcp/configurations`.

## Requests

The client is the one Pydantic AI uses, over streamable HTTP, then the older SSE when the first list finds no answer to
the newer. Under it, each request goes to `secrets` (`/mcp/stream`), which adds the key or the token and answers as the
server does.

An address is kept as it will be called: HTTPS, its host in lowercase, a port only when it isn't 443. Any other is
refused (`address_not_allowed`). `secrets` keeps it, never changed once added, and the tools that were picked. It
refuses:

- another host than the connection's, and any redirect, so a token goes nowhere else;
- any method but those of a session, `tools/list` and `tools/call`;
- a tool that wasn't picked;
- an action without the effect it is, with exactly these arguments: its digest is in the claim and in your yes
  ([effects.md](effects.md)).

A key or token the server repeats in an answer is masked before `jess` gets it.

## Signing in

`POST /api/mcp/look` says the ways a server takes, the best first: `open` (it asks for nothing), `registration` (Jess
registers itself), `key` (the secure field) and `app` (the client ID and secret of an app you make there). A refusal is
`mcp_refused`, with `refusal`, why, and `ways`, those left. `PUT …/way` takes another until the first one worked. The
redirect is Jess's own address, `/oauth/callback`, which goes on to `/settings/connections` with `server`, the one that
signed in, or `sign_in`, the refusal. Tokens are renewed by `secrets`, one renewal at a time.

After a sign-in, or `POST …/try`, the tools are listed. When a new vault lost a server, its next sign-in or try tells it
again.

## Tools

- **Reads and actions:** a tool the server doesn't mark as read-only is an action. One that acts and isn't marked as
  only adding may delete, so you are always told of it at least.
- **Pinned** (`pins.py`): title, description, input and those marks are kept as in the first list. Later, a tool that is
  new or that differs is withheld: `offered` holds what the server says now, `differences` each part that changed.
  `POST …/accept` names the digest you saw, and is refused when it changed again. Accepting forgets what you allowed the
  tool alone.
- **Checked at each use:** the server lists its tools again in the same session, before a read and before an action is
  made. One that changed isn't used, and one card says so (`mcp.changed`). An API lists nothing itself: its operations
  stay as you accepted them.
- **Limits:** 500 tools for a server, 20,000 characters for one tool's description and input, 8,000 for an API's
  operation. A longer one isn't listed.

## In a run

- **Whose:** a server belongs to a space. A run gets those of its task's space, of what its chat was opened on, or of
  its routine; a sub-run, those of its run. One about nothing in particular gets them all, and one whose item was
  removed meanwhile gets none. The executor looks again at each call.
- **Grants:** `services.read` for every run but a tried part of a routine and the interview; `services.act` not for a
  sub-run either. A researcher has `services.search` too, and with it only the tools that
  [search the web](#searching-the-web-with-one).
- **How many:** up to 24,000 characters of descriptions, in one order. The others are found with `services_find`, and
  offered from the next step on.
- **A read** answers `ServiceAnswer`, cut at 20,000 characters, an image only mentioned. For
  [an import](imports.md#from-a-connected-app), all of it is kept, by a script. It is someone else's words, marked,
  checked for orders and tainting the run, unless you said that only you write there (`only_you_write`). The run's
  sources name the server, so a text that goes elsewhere warns that it uses what the service answered.
- **Notes of meetings** ([after a meeting](after-meetings.md)): what Jess goes through in a service is copied, or only
  linked with `links_only`, which you set with `PATCH /api/mcp/servers/{id}`, or with "Keep a copy" on its page.
- **An action** is an effect, `mcp.call` or `mcp.call_deletes`. Code can't tell whom it reaches, so it counts as
  reaching someone and as not undoable: a run that read outside words always asks, whatever you allowed. Its card shows
  every argument: the short ones as facts, the others quoted whole. The safety checker is told their lengths, never
  their words. The run learns that it was done, not what the server answered. A call the server doesn't take, by MCP's
  own error, failed and did nothing.
- **What I can do alone** lists each action by itself, "use "Add a note" in Notes". A rule is for one tool in one space,
  never for a recipient. It is forgotten when you accept a change to the tool, or its server moves to another space.

## In the sandbox

A server made to run on your own computer runs in [the sandbox](sandbox.md) instead (tech §5.2). From there it is a
server like any other: its tools are picked, pinned and checked at each use, its answers are someone else's words, its
actions ask.

- **What you paste** (`configuration.py`): `POST /api/mcp/configurations`, the `mcpServers` other assistants take, as
  bytes, since it may hold keys: no log and no idempotency key has it.
  - Code reads it, never a model. It takes the package, not the command: `uvx`, `pipx run`, `uv tool run`, `npx`,
    `npm exec`, `pnpm dlx`, `yarn dlx` and `bunx`.
  - A variable whose name or value looks like a key's is one: its value goes straight to the vault, and only its name is
    kept (`keys.py`).
  - Of a server on the web it takes the address and one header, which holds its key: it is then a connection as in
    [Requests](#requests), whose key is saved already.
- **What can't run is said**, one reason for each: its address isn't an HTTPS one of the public web, it needs your files
  or a program of yours, it needs Docker, it isn't a package Jess knows how to start, its key is in its command or
  inside a longer variable, such as a header in JSON or a parameter of an address: a placeholder stands for a whole
  variable only.
  - One that asks an accepted site for something without its placeholder in a header or the address is noted when it
    happens (`key_missed`), and its page says so. That is judged by the hosts its run was started with (`mcp_hosts` in
    the run's state): a site you allow meanwhile counts from its next start.
- **Its package** (`packages.py`, `npm.py`): looked up on `POST …/version`, by the rules of
  [the script library's packages](scripts.md#packages): the public index, by hash, a week old, no known hole, no code
  run. Node's are npm's, with its install scripts off. What was found is `offered`, and nothing runs before
  `POST …/version/accept` names its digest, which covers all it needs. A newer one is looked for when you ask, and the
  accepted one runs until your yes.
- **Its run** (`runs.py`, `programs/serve.py`): one of its own, under the run that asked, with no tool of Jess's. It
  holds its packages and its folder. Its environment is the sandbox's few variables, those of its configuration, and a
  placeholder for each key. The sandbox's own win, so the `PATH` and `HOME` of your computer are never used.
- **Its process** (`process.py`, `kept.py`): started at its first use in a run, spoken to over the connection `jess`
  opened, ended with the run. One unused for a minute ends before, since it holds one of the sandbox's places, and
  starts again when it is needed. One that stops or doesn't answer in 3 minutes ends its call alone, `server_stopped` or
  `server_silent`, and the next use starts another.
- **Its folder** is `workspaces/server-folders/<id>`, 32 MB at most: beyond that, what a run changed isn't kept. Nothing
  backs it up. It is written back when the process ends by itself, and deleted with the connection. One process has it
  at a time (`folders.py`, a lock in the database that the API and the worker share), so runs take turns with a server:
  one that isn't being used ends within seconds when another run waits for it, and one that waits 90 seconds is told
  `server_busy`.
- **Its hosts** (`reached.py`): those its configuration names in an address, then those you add, 20 at most. `secrets`
  holds its keys to exactly these (`local_keys.py`), and refuses one that isn't on the web. The proxy refuses any other,
  and one card offers it (`mcp.host`): a yes adds it, from its next start, and a no, or a week without an answer, isn't
  asked again. Each of its keys, 5 at most, must be in every request ([egress.md](egress.md#keys)).
- **Each use is allowed by `secrets` first** (`POST /mcp/uses`), by the same rules as a request to one on the web,
  though `jess` makes the call itself. Code Jess writes never gets these keys.

## An API

A service with no MCP server is connected from what its API's description says (tech §5.8). From your yes on it is a
server like any other: its operations are tools, picked and pinned, its answers are someone else's words, its actions
ask.

- **Adding one:** `POST /api/mcp/apis`, with an `address` or the file itself (`description`). At an address, a run of
  its own fetches the page in the sandbox, with no key and nothing of yours (`connections.describe_api`). `POST …/read`
  reads it again, until you accepted.
- **An OpenAPI file** (`openapi.py`), 3.0 or later, in JSON or YAML, is read by code, never by a model. An operation
  that Jess can't make, or that is too long, is left out and counted (`left_out`). Swagger 2 is refused, and says so
  (`not_an_api`).
- **Anything else is documentation:** a [researcher](web-research.md) follows it and drafts the operations
  (`drafting.py`), 60 at most. Code keeps only what the pages it read say: the address, and each operation's method and
  path. `pages` names those pages. One left out still counts as an address that no argument may lead to.
- **What is a read** (`reading.py`): a GET with no word for doing something, such as "send" or "delete", in its name,
  its path or the first word of its title, and no parameter such as `action`. It must also show that it reads: its path
  only names things (`/notes/{id}`, `/notes/search`), or the API's own name for it starts with a word for reading and
  says more than its path does. Everything else, an unknown word included, is an action that may delete, whatever the
  description says: anyone may have written it, and a wrong guess only costs you a question.
- **Your yes** (`mcp.accept_api`): the proposal shows the hosts, where the key goes and the operations, and which hosts
  are on a domain registered in the last 30 days or that couldn't be checked. `POST …/accept` names the digest you saw,
  and may say another place for the key. Until then `secrets` knows nothing of the API, so it has no field for a key and
  no request leaves. Its hosts never change afterwards: for a new description, remove the API and connect it again.
- **Its key** goes in the secure field, bound to those hosts, and `secrets` puts it in a header, in the address's query
  or as basic authentication. A token of an API that signs in with OAuth is pasted like a key. A key in a cookie isn't
  supported.
- **A request is written by `secrets`** (`jess_secrets/mcp/apis.py`), from the operation it kept: `jess` names it with
  its arguments, never an address. It refuses an operation that wasn't picked, an action without its effect, and an
  argument that would lead elsewhere: a part of the path with a slash, `%`, `?`, `#`, a dot part or nothing in it, one
  that spells another operation's path, a header that changes the host or the method, a `_method` field. Redirects
  aren't followed. Files can't be sent. The key is masked in the answer.
- **What it answers:** text, JSON and the like are given to the run, anything else is only mentioned, and kept as a file
  by an import. An answer that isn't a success counts as a failure, with its status, and one of 500 or more as the
  service breaking, which may have done it all the same.
- **The test call** (`POST …/try`, and after the key is saved) is a picked read that needs no argument. With none,
  nothing is tried: it works once `secrets` holds a key, or another than the refused one, and a wrong key shows at the
  first use. An API connected without a key that answers 401 is `needs_key`: connect it again, and say where the key
  goes.
- **In a script,** `services_use` calls a tool of any connected service, an API's or a server's, by its name. It is
  [one of Jess's tools](scripts.md#jesss-tools-in-a-script): the script has no key and reaches no host for it, a read
  taints its run, and an action raises the card a chat's does.

## Health

`working`, `expiring` or `broken`, as for an account. A refused sign-in or key is recorded by whatever met it, a run or
a try: its tools leave every run at once, and one card says it (`mcp.ended`), with Reconnect. The run goes on. No answer
changes nothing. The card closes once it works.

Removing a server deletes its secrets first, then its tools, your rules about them and its cards. None of this can be
undone.

## Searching the web with one

In Tools and models, tools that only read can search the web in the place of Jess's own search (`PUT /api/mcp/search`,
`searching.py`). The [researcher](web-research.md#searching) gets them as they are, whatever they are called and
whatever their space, and no other tool of yours.

## Tests

`tests/test_finding_connections.py` connects an invented service from "Connect my Ledgerly" to a use of its tools, on an
invented web (`tests/finding_desk.py`), and holds each refusal and warning. `tests/test_pasted_configurations.py` holds
that a pasted key reaches no model, no log and no row, and `tests/test_searching_with_a_connection.py` the search.

`tests/fake_mcp.py` is a server with its own sign-in, as a function of a request. `tests/test_secrets_mcp.py` holds what
`secrets` refuses, `tests/test_mcp_sse.py` the older transport over real connections, `tests/test_mcp.py` the ways to
connect, the pins, the spaces and the health, and `tests/test_mcp_actions.py` what no run gets around.

`tests/test_local_mcp.py` connects a small Python server and a small Node one (`tests/local_servers.py`) from a pasted
configuration, with the real `uv` and `npm` on invented indexes, and holds what they can't do. A stand-in for the proxy
(`tests/egress_stand_in.py`) follows what the real `secrets` answers it; the proxy's own refusals are
`tests/test_egress_proxy.py`, and what keeps runs apart is `jess sandbox-probe`. `tests/test_local_mcp_configuration.py`
holds what is read from a configuration, `tests/test_local_mcp_secrets.py` what `secrets` refuses.

`tests/fake_api.py` is an API with its file and its documentation. `tests/test_secrets_apis.py` holds what `secrets`
refuses of one, `tests/test_api_descriptions.py` what is read from a file and kept of a draft, and `tests/test_apis.py`
connects one each way, up to a read, an action's card and a script.
