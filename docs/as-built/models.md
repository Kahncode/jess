# Models and their costs

Calling a model through `secrets`, which holds the key, paid from a budget code enforces (tech §2.5, §4.3, §4.7; D95,
D99, D100, D160; migrations 0043, 0045, 0050, 0061, 0085, 0087 and 0106). Part of the [backend](backend.md); how to call
a model: [the guide](../guides/calling-models.md).

## Models and costs

- **The streaming route** (`jess_secrets/streaming.py`, `POST /forward/stream`): a line with the service's status and
  headers (`shared/stream_contract.py`), then its body as it arrives. The checks and the use's record are the broker's
  own; Google's connections and the Maps key, whose requests have rules of their own, are refused here. The end of a
  chunk that could be the start of the secret is held back until the next one tells, so the value is masked across
  chunks too. An answer that was cut, or is over 10 MB, cuts the connection to `jess`.
  `tests/test_secrets_streaming.py`.
- **The key** (`jess/commands/models/key.py`): the secret `openrouter`, of no connection, for `openrouter.ai` alone.
  `POST /api/models/key/fields` opens its field, in place of the key there is or the one the vault lost.
  `POST /api/models/key/test` tries it (`GET /key` at OpenRouter, which costs nothing), refuses one that can't pay
  (`no_credit` when the account has none left, from `GET /credits`; `key_limit_reached` when the key used up its own
  limit; what OpenRouter doesn't tell passes), then reads the models and turns on the routine `models.prices`
  (`daily.py`), which reads them every day.
- **Prices** (`jess/commands/models/prices.py`, table `model_prices`): each model that writes text and has a fixed
  price, with the dearest price of a token read (written to the cache) and written (thinking). A list that can't be read
  leaves the last one. Beside its price, a model keeps its public score (`score`, the general index of Artificial
  Analysis in the list's `benchmarks`, out of 100) and when it ends (`ends_on`, the list's `expiration_date`); one
  missing or of another shape is none, and never leaves the model out.
- **The monthly look** (`look.py`, the routine `models.look`, on the first at noon UTC; D160): a script that reads the
  list again and compares each pick that writes text (main, cheap, a role's own) with the others, by the tokens the
  ledger has for that model in those roles last month. It changes nothing. The daily read runs it until it worked once,
  which turns it on, so a first card can come on any day of the month. It is in Automations, where it can be paused.
  `tests/test_model_look.py`.
  - **What counts** (`comparing.py`, pure, where each number has its reason): 5 points better at up to 10% more, or at
    least 25% and $1 a month cheaper at no more than 2 points less. The one worth most is what it saves, plus what you
    spend times the part its score gains. Left out: a model without a score, with a price of zero, that ends, without
    tools, that can't see when yours can, or that holds less than yours up to 200,000 tokens; and the list's variants
    (`:batch`, `:free`) and moving aliases (`~`). A pick with no calls last month isn't compared.
  - **The card** (`suggesting.py`, `models.better`): one a month at most, whatever came of it, with no time to decide
    by, so it never notifies. It closes at the month's end. Its two costs are last month's tokens at each model's listed
    price of today, so yours may differ from what Costs says, where cached words cost less. "Use" is the usual change of
    model, with undo, and is refused if you picked another since. A model declined or dismissed isn't suggested again,
    for any role or in place of one that ends, until its score or its price for words differs.
  - **One that ends** (`models.ending`): each daily read raises a card for a pick with an end date, once for each date,
    to decide by 18:00 the day before. It suggests the cheapest model as good as yours, else the one whose cost is
    closest, and raises no card when every model that could is one you declined; for speech and the brain's search,
    whose lists have no scores, the cheapest with zero data retention. The list of voices gives no end dates, so reading
    aloud has no such card.
  - A card closes by itself, which is no answer, when you pick another model, or when the model it suggests ends or
    leaves the list.
- **Models that transcribe** (`jess/commands/models/speech.py`, table `speech_models`, migration 0045), read with the
  others: those of OpenRouter's transcription list that `GET /endpoints/zdr` offers with zero data retention, at their
  dearest offer. The lists give no unit, so the price for a second of sound is worked out: by tokens when what is
  written has a price, by the hour from $0.01 up, by the second otherwise. `GET /api/models/speech` lists them.
- **Models for the brain's search** (`jess/commands/models/embeddings.py`, table `embedding_models`, migration 0061),
  read with the others: OpenRouter's embeddings models offered with zero data retention, at their dearest offer for a
  token read. `GET /api/models/embeddings` lists them, the cheapest first. What the lists of models that keep nothing
  share is `private.py`.
- **Models that read aloud** (`jess/commands/models/voices.py`, table `voice_models`, migration 0085), read with the
  others: those of OpenRouter's `GET /audio/speech/models` offered with zero data retention, at their dearest offer,
  that list voices, give PCM and take a part of 300 characters. A price for what is read is for a character; one for the
  sound is for its tokens, or for the second when it is the only one. `GET /api/models/voices` lists them with their
  voices, the cheapest for a brief first.
- **Roles** (`jess/commands/models/roles.py`, table `model_choices`): the main and the cheap model, and a role's own.
  - `chat`, `planning`, `drafting`, `classifier`, `summaries`, `research`, `vision` (the pictures you add) and
    `speech_to_text` are offered, the last with the cheapest model that transcribes unless it has its own; `embeddings`,
    Brain search on the screen, has none until you pick one, and none again when you take it out: the brain is then
    searched by its words.
  - `text_to_speech`, Reading aloud on the screen, has none until you pick one either, with one of its voices
    (`model_choices.voice`).
  - `research`, for [the web](web-research.md), for writing [readers of files](sources.md#any-other-kind) and for
    [the upkeep](upkeep.md), follows the main model.
- **A call** (`jess/ai/`): Pydantic AI's OpenRouter model on a transport of Jess's own, which reserves, sends through
  `secrets` and settles.
  - Its worst case is the request's size in bytes, or the model's context if that is less, as tokens read, and the most
    it may write (16,000 tokens unless its agent says otherwise).
  - OpenRouter's own figure settles it. Without one, as for a reply cut or stopped, it is worked out at three bytes a
    token and marked `estimated`.
  - When nothing tells how much was written (no answer in time, `secrets` lost during the call, or an answer that wasn't
    streamed and was cut), it counts as the most it could write.
  - An error the provider answers costs nothing, and neither does a call that never left (`not_sent` from `secrets`: no
    connection was made).
  - `tests/test_model_calls.py`.
- **A search of the web by OpenRouter** (`jess/ai/web_search.py`), when [you chose it](web-research.md#searching): a
  background call of the model for `research`, whose own words are never read, only the pages OpenRouter attaches. Its
  engine and its number of results are fixed, as they make its fee. The worst case adds that fee and 40,000 tokens for
  what the model reads of the results; without OpenRouter's figure, both are counted, with the most it could write.
  `tests/test_paid_search.py`.
- **Calls of a model that keeps nothing** (`jess/ai/private.py`): speech, embeddings and reading aloud. Each asks for
  zero data retention and is reserved at the most it can cost. The first two answer whole and are settled from
  OpenRouter's figure.
- **Embeddings** (`jess/ai/embeddings.py`) are asked for by the `brain` container, at an address of the API that only
  its network reaches (`jess/api/brain_relay.py`, port 8083, with the token they share): `GET /model`, the model and
  whether a call would be made now, and `POST /v1/embeddings`. They are background calls, which a limit stops, reserved
  at one token a byte; the text is never logged. A call for another model than the one picked is refused
  (`409 embedding_model_changed`). `tests/test_brain_relay.py`.
- **Reading aloud** (`jess/ai/reading.py`, `POST /api/reading`; D176): the app sends the words as they are said, at most
  300 characters at a time, and gets the sound as it comes: 16-bit PCM of one channel, its rate in `X-Jess-Rate`.
  - It is a background call, which a limit stops.
  - The answer is sound alone, with no figure, so it is settled as `estimated`: the characters sent, and the seconds of
    sound that came where the sound has a price.
  - When the app leaves, the call is closed and settled at that.
  - The route is `@streamed` and `@unlogged`: neither the words nor the sound is stored or logged.
  - `tests/test_reading.py`.
- **The ledger** (`jess/commands/costs/ledger.py`, table `cost_entries`): reservations take turns under a lock, so two
  can't take the last of a limit. A call never settled, as when Jess stopped during it, keeps counting at its worst
  case. A call settled is an event `cost_entries` of the [live stream](backend.md#live-updates), so the meter of an open
  app follows; one reserved is not.
- **Limits** (`jess/commands/costs/limits.py`, table `allowances`): $20 a month for everything until you change it, and
  one for a space, a project (with the projects inside it), a routine or the key of
  [another agent](agent-keys.md#talking-to-jess), which the run of a call names. The month is the one it is
  [where you are](trips.md). A background call needs room in each that applies; a typed one is never refused, and
  counts. Removing a space or a key removes its limit; its calls stay in the ledger.
- **The card** (`costs.limit`, `warnings.py`): at 80% of any limit, then at it, once each a month, with Raise to half
  more. Both count settled calls only. A background call refused before the limit is reached, as it needs more than is
  left, raises another card, once a month too. A change of the limit closes it, and so does the month's end.
- **The views** (`views.py`): `GET /api/costs` is the meter; the breakdown puts each call under its routine, or else its
  project, or else its role, then by space and by model. `GET /api/costs/items/{item_id}` is what a task or a project
  cost, this month and in all; an automation shows its month, and each of its runs its own. The screens:
  [the front end](frontend.md#model-and-search-costs). `tests/test_costs.py`.
