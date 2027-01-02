# Doing something on a website

One thing on a website, such as sending a form, done in a browser of its own once you said yes to exactly that
(M19). The target: [tech §5.5](../spec/technical/05-connectors.md),
[tech §1.3 to §1.6](../spec/technical/01-backbone.md) and [D222](../spec/decisions/d201-d250.md);
what was tried first: [sandbox-spikes.md](../research/sandbox-spikes.md).

| Where | What |
| --- | --- |
| [jess/tools/websites.py](../../jess/tools/websites.py) | `website_do`, which asks you, and `browser`, of the run your yes starts |
| [jess/commands/websites/](../../jess/commands/websites/__init__.py) | the effect, and how its end is decided |
| [jess/agents/website_doer.py](../../jess/agents/website_doer.py) | the run that does it |
| [jess/browser/](../../jess/browser/__init__.py) | what any browser does for Jess (`interface.py`), which addresses it may use, and Chromium in the sandbox |

## From the request to its end

1. **A run asks**, with `website_do`: the page to start from, the exact thing, each value by the name of its field, the
   files of its task to give, and any other site it must send to. A sub-run and a script can't.
2. **A card asks you,** each time: no rule allows it (`Limit.EACH_TIME`). It shows the site, the thing, every value
   whole, the files and the other sites. Your no holds for the page, whatever words the run finds for the thing.
3. **Your yes** makes the [effect](effects.md) `website.act` ten seconds later, which starts a run.
4. **The run** has one tool, `browser`, and what the card said. It is told nothing of you, of your tasks or of how to
   work with you, and is tainted from its start. Its model is the `research` one, and it has 40 requests and 13 minutes.
5. **Its answer is typed:** `done`, `not_done` with why, or `unsure`. Code holds it to what the browser did:

| It says | The browser | The effect ends |
| --- | --- | --- |
| `done`, with the page's words that say so | clicked, and the page says these words now and didn't before | `done` |
| `done` | clicked nothing, or the page doesn't say them | the model is asked once more |
| `not_done` | sent nothing since it began to fill in | `failed`, with why in Jess's own words |
| `not_done` | sent something since, or its last step that may do something gave no page | `uncertain` |
| `unsure` | filled in or clicked something | `uncertain` |
| nothing: stopped, cut short, out of time | filled in or clicked something | `uncertain` |

An `uncertain` one asks you what you find, with the page to check, and is never tried again. A file that changed since
your yes ends it before the browser opens.

What the site gave to download, and a picture of the last page, are kept with the files of the task, under
`from-websites/`. When they can't be, what came of the action stands.

## What a page can't do

- **Add an action.** `type` takes the name of an approved value, never text. `choose` takes an option the page shows,
  `attach` an approved file. No step takes an address: `open` is the card's page.
- **Be read as orders.** Its words and its controls go through the [checks of other people's words](outside-words.md),
  as any page's.
- **Lead elsewhere.** `jess/browser/hosts.py` says what each address is:
  - the site's own, those of the same owner (`pay.example.com` for `forms.example.com`) and those on the card: pages
    are opened and read, and things are sent there. The run's list has all of them from its start, at ports 80 and 443
    (`StartEgress.domains`), as nothing asks before a redirect;
  - another public one: only parts of a page, such as a picture or a script, 60 at most. Only reads go there, and no
    page of it is opened or read, in a frame either. A frame without an address (`about:srcdoc`, `data:`) is read only
    when it never showed another site's page, and no page around it is another's. A script of the site may still put
    what it knows in the address of a part: that is at most what you approved for the site;
  - one inside a network, or on another port: nothing. The proxy checks it again once the name is resolved, and a
    redirect as any request.
  - Those refused are shown to the model, and kept in what the run recorded (`refused`).
- **Find a browser without your yes.** `secrets` opens the way out for an unused grant alone, and uses it up
  (`StartEgress.effect`). Only then can it have whole domains, and its list of hosts grow (`widen_egress`), 100 at most.
  Never for a run with a key.

## The browser in the sandbox

- **Chromium** is Debian's `chromium-headless-shell`, pinned with the image's other packages by `DEBIAN_DAY`, and driven
  by Playwright, pinned by `uv.lock`. The two are pinned apart, so the image's build opens a page with both. Move
  `DEBIAN_DAY` for Chromium's security fixes.
- **Its own sandbox is off** (D222): it needs namespaces that a run can't make. The run holds the page instead, and
  there is nothing else in it: one session, its approved values, and the proxy.
- **Each session is a run**: a profile in its `/tmp`, gone with it. Nothing is kept for the next one.
- **Limits:** 15 minutes, 1 GB, 200 processes and threads, 256 MB of files. A session takes 250 to 500 MB.
- **One at a time**, in a [place of its own](sandbox.md#places).
- **Jess speaks to it by lines of JSON** (`jess/browser/in_sandbox/browse.py`): a step goes in, and the page as it is
  then comes back, as text and numbered controls, 20,000 characters and 150 controls at most.
- **Stop** closes the connection the run lives by, and its processes end with it.
- **Certificates** are checked by the proxy, which opens TLS; Chromium takes the proxy's as it is.
- **WebSockets don't work**, as the proxy lets none through.

Another browser would be another class with the methods of `Browser`. Logins, routes and the live view are not
built yet.

## Tests

- `tests/test_websites.py`: from the request to each end, with a browser that is a stand-in; a page that gives orders to
  a model that follows them; an interruption and a Stop; which runs have the browser.
- `tests/test_browser.py`: which addresses it may use, and that a page's parts are allowed together.
- `tests/test_secrets_egress.py`: a yes opens one way out, which grows within its limits.
- `python -m jess sandbox-probe` tries the [rules of a run](sandbox.md#what-a-run-cant-do) in a browser's too.
- `tests/sandbox/website.py`, in CI's `stack` job, on the real containers: a form filled and sent once on a test site, a
  redirect to another host of the site, a redirect and a form to addresses inside a network, another site's frame that
  isn't read, nothing kept between sessions, and Stop.
