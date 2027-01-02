# Using a Claude or ChatGPT subscription from Jess

Checked on 02/01/27, for M21: the providers' own pages, and a few calls of `claude -p` (Claude Code 2.1.353) on a Mac
with a real subscription. Evidence, not instructions. Both providers have changed these rules several times in a year:
read their pages again before building.

## Claude

- **Allowed or not: unclear.** [Anthropic's legal page](https://code.claude.com/docs/en/legal-and-compliance) "does not
  permit third-party developers to offer Claude.ai login into their own applications", and developers "may not collect,
  store, or intermediate Claude.ai credentials or session tokens". The same page says this doesn't prevent "an end user
  from signing in to the unmodified Claude Code binary with their own Claude subscription". It doesn't say whether an
  open-source app that starts that binary counts as such an application.
- **What it draws from:** `claude -p` uses [the subscription's own
  limits](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan) (page of
  30/10/26). A change announced for June 2026 was paused.
- **As a plain model, tried:** with `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`,
  `--disable-slash-commands`, `--no-session-persistence` and `--system-prompt`, it starts with no tools and no MCP
  servers. A one-word answer took 1.9 s in all, 0.8 s of it the model's. It streams with `--output-format stream-json
  --verbose --include-partial-messages`.
- **Typed answers, tried:** `--json-schema` gives `structured_output`. It took three turns and 4 s for a small object.
- **Tools of ours:** no page describes giving tool calls back to the caller instead of running them. Two ways to try:
  our tools offered by an MCP server of the bridge, which holds each call until Jess has run it; or tool calls written
  as typed answers. Not tried.
- **Limits, tried:** the stream has a `rate_limit_event` with `status` (`allowed`, `allowed_warning`, `rejected`), and
  for `five_hour` and `seven_day` the part used (`utilization`, 0 to 1) and `resetsAt`, in Unix seconds. Reaching a
  limit wasn't tried.
- **Signing in without a screen:** `claude setup-token` prints a token valid for a year, given as
  `CLAUDE_CODE_OAUTH_TOKEN`. `--bare` doesn't read it. Tried: with a made-up token and a local server in the place of
  Anthropic's, it sends that token as `Authorization: Bearer`, so a proxy can put the real one in. `ANTHROPIC_API_KEY`
  goes before it, so it must be unset.

## ChatGPT

- **Allowed, in preview:** OpenAI documents [plan usage for open-source and locally hosted
  apps](https://developers.openai.com/siwc/token-sharing-open-source), with no secret or partner key
  (`client_id=dynamic_agent_client`), for Plus and Pro. A guide covers a virtual machine. Another of its pages says Sign
  in with ChatGPT is for selected partners; the pages don't settle this.
- **No Codex needed:** the app calls `https://api.openai.com/v1/responses` with the user's token, `store: false` and
  `stream: true`. Function tools are supported, in namespaces or as `additional_tools`, and so are images where the
  model takes them. Not accepted: a system message (`instructions` instead), `temperature`, `max_output_tokens`, the
  provider's own tools. `GET /v1/models` lists the models. Typed answers, embeddings and context sizes aren't mentioned;
  speech isn't supported.
- **Signing in:** the browser must come back to `http://127.0.0.1:<port>`, on the computer it runs on. For a server, the
  guide says to sign in on your computer and copy the credentials over. Pasting the address the browser ends on isn't
  documented, and not tried.
- **Tokens:** an hour for access; 30 days to refresh, replaced at each refresh. Hosts: `auth.openai.com` and
  `api.openai.com`.
- **Limits:** `429 subscription_sharing_usage_limit_exceeded`, also as `response.failed` during a stream, with no reset
  time: the docs say not to guess one. Nothing tells how much is used. You can set a weekly cap for an app in ChatGPT.
- **The other way, `codex app-server`,** chosen in D213. From its documentation and from a service of the owner's that
  runs it; not tried here:
  - **Signing in with a device code:** `account/login/start` with the type `chatgptDeviceCode` gives an address and a
    code to type there, so it works for a server. `codex login --device-auth` does the same.
  - **As a plain model:** `thread/start` takes `baseInstructions`, `ephemeral: true`, `environments: []`, and our tools
    in `dynamicTools`, with `isolatedDynamicTools: true`. Each call of one comes back as `item/tool/call`, for us to
    run.
  - **Limits:** `account/rateLimits/read` gives `primary` and `secondary`, each with `usedPercent`, `windowDurationMins`
    and `resetsAt`.
  - **Allowed or not:** OpenAI's pages say this sign-in isn't permitted for commercial or hosted services. Jess is run
    by its own user, on their server.
