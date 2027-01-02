# Searching and reading the web

How Jess looks something up, with a link for each thing it says, and why a hostile page can't make it send anything out
(M14). The target: [tech §1.3, §1.4](../spec/technical/01-backbone.md), [§5.4](../spec/technical/05-connectors.md),
[D180 and D181](../spec/decisions/d151-d200.md). Migration 0098.

| Where | What |
| --- | --- |
| `jess/tools/web.py` | the three tools: `web_research` for a chat, a task or a routine's part, `web_search` and `web_open` for the researcher alone |
| `jess/agents/sub_runs.py` | a run that starts another and waits for its typed result |
| `jess/agents/researcher.py` | the researcher: a sub-run on the `research` [role](models.md) |
| `jess/web/` | the addresses it may open, the search, the reading of a page, the report, the [route](#the-route) |
| `jess/web/in_sandbox/` | the programs that go to the web, in the [sandbox](sandbox.md): one searches, one reads a page, and one tries fixed addresses for [the home route's test](home-route.md#the-guide-and-its-test) |

## The researcher

- **It knows nothing of yours but its question:** no chat, item, space, name, time zone or way of working. It has two
  tools, or [those of a connection](#searching) in the place of its search, and no command. Its first message is today's
  date and the question.
- **A sub-run** has a run's lease and is stopped with the run that waits for it. Whatever it was granted, it is refused
  a tool that isn't for sub-runs, any question or card to you, any effect, and a sub-run of its own
  (`NEVER_IN_A_SUB_RUN`, and the executor). It gets 25 requests and 10 minutes, unless what starts it sets others.
- **The report** is typed: the answer, each claim with its page and that page's words, the pages used, and what couldn't
  be read with why. Code drops a claim whose page wasn't read in this run, and then the answer is only what the claims
  left say. With no claim left, or none made, the answer is empty. It doesn't check that a page says what the claim
  quotes.
- **Two other tasks:** finding [how a service connects](services.md#finding-one) (`jess/agents/finding_connections.py`),
  from what you asked and by the skill `connect`, and drafting [an API's description](services.md#an-api) from its
  documentation (`jess/agents/describing_apis.py`), each with the same tools and limits, other instructions and another
  typed result. The second starts from the page you gave and the addresses on it, and is told nothing but that page's
  address.
- **It taints** the run and the chat that read it, even when it is empty.

## Which addresses

An address is opened only when it was given word for word: in the question, in a result, or on a page read in this run
(`web.given`). Any other is refused (`address_not_given`), so a page can't have your words written into one.

- **An address in the question** counts for a run that read nothing of anyone else's. For a tainted one, whose question
  may have been dictated, it counts only if you wrote it in that chat or in the task, or if a page there was already
  opened at it. So an address from an email or a file is opened once you paste it. The report gives the others as
  unread, but not a bare name: Node.js is written as a site is.
- **Where it may lead** (`addresses.py`): `http` or `https`, a public name or IPv4 address, on any port, without a user
  name in it. Anything else is refused (`address_refused`). A redirect is checked as a new address, 5 at most. The
  [proxy](egress.md) then checks the address each name resolves to, but
  [not from home](home-route.md#what-isnt-protected).
- **Each page and each search has its own way out,** to its own hosts alone, with no key.

## The route

Each search and each page goes out from your home when the [home route](home-route.md) is turned on and its computer
answers, from the server otherwise (`route.py`). The model provider's search doesn't take it.

- **A page** that home doesn't bring back within 20 seconds, or a site refuses there (401, 403, 407, 429, 451, 502, 503
  or 504), is asked once from the server, and its later redirects too. A 404 is the page's own answer.
- **A search** that no engine answers from home is tried once from the server.
- **What refused the server** is noted during the run, for [the card](home-route.md#the-card) that proposes the home
  route.

## Searching

- **By itself, the default:** `engines.py` is the only place that names engines. [ddgs](https://github.com/deedy5/ddgs),
  an open-source library (MIT) in the sandbox's image, asks five at once, and code merges what they answer. Its version
  and hashes are in `uv.lock`, group `sandbox`.
- **An engine that refuses** is left alone for 10 minutes, then three times longer at each refusal, up to a day (table
  `engine_rests`), on the route it refused alone: one that refuses the server may answer your home. One that gives
  nothing while another finds something counts as refusing. An answer clears it.
- **When all refuse,** the search is refused (`no_search`), and nothing paid is asked.
- **When no search of a run worked,** whatever stopped them (the engines, the sandbox, the provider), the report says so
  and code adds it to the chat's reply. A page that couldn't be reached is in the report as unread, with why.
- **The model provider's search** is the other choice, in Settings, Tools and models (`settings.web_search`). It is
  [a model call](models.md), counted and stopped at the same limits.
- **Or a connection's tools** that only read, picked there too (`connection`). The researcher has them in the place of
  `web_search`, and an address in their arguments must be one it was given, as for a page
  (`jess/commands/mcp/searching.py`). The addresses in what they answer can be opened next. A refusal is said, and
  nothing else searches instead. When the last of them is removed, or acts once you accepted a change to it, Jess
  searches by itself again.

Tried on 28/12/26 through the real proxy with its certificate, once, from one connection: two engines gave ten results
each, one gave none and two refused.

## Reading a page

- `read_page.py` fetches it without cookies or keys, runs no script, and gives its text with its links, each to be
  opened as it is shown. What a page hides, its menus and a form's controls are left out. A PDF goes to
  [the process that reads files](sources.md#the-process-that-reads-a-document).
- **Limits:** 10 MB, 200,000 characters (6 million for the description of an API, which code reads), 45 seconds for each
  address, 20 from home. The model reads 30,000 characters at a time.
- **A page that seems to give orders** is held back and counts as unread. [No card asks you](outside-words.md) about it.

## What you see

Under an answer, the pages its claims are from. In Show work, each search and page, and what was refused. No search and
no page raises a card, but for the one that [proposes the home route](home-route.md#the-card), once ever and in Jess's
own words.

[Research before a task](task-research.md) and [Tell me when](watching.md) read the web too.

**Not built yet:** a script's step that asks a researcher.

## Tests

`tests/test_web_research.py`, a chat's question from end to end on an invented web (`tests/web_desk.py`): the links,
what the researcher is told, a page that asks for your words, the redirects, the refusals, the taint, no card.
`tests/test_web_pages.py`: the addresses, the text of a page and its limits. `tests/test_sub_runs.py`: what a sub-run
may never do. `tests/test_paid_search.py`: the provider's search and its price. The
[model benchmark](../guides/model-benchmark.md) has questions to look up.
