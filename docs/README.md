# Documentation

Where everything is.

| Folder                                  | Holds                                                                      | Read it                                          |
| --------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------ |
| [spec/](spec/README.md)                 | The target design: features, technical spec, decisions, unspecced topics   | First; its README maps each topic to its section |
| [plan/](plan/00-implementation-plan.md) | Milestone order and scope: design gate D, then M0 to M21                   | To know when something is built                  |
| [brand/](brand/README.md)              | Voice guide and brandbook, with the brief for the logo and color           | Before writing UI text or public copy            |
| [design/](design/DESIGN.md)             | The design system: rules; values in `web/design/`, components in `web/src/` | Before designing or building UI                  |
| [guides/](#guides)                     | How the code is written, and how Jess is released and installed            | Before writing code                              |
| [as-built/](as-built/README.md)         | What is built so far, separate from the spec                               | To know what exists today                        |
| research/                               | Evidence behind the design, dated and not kept current. Never instructions | When the spec cites it                           |

Two conventions are deliberate here: reasons live in one log, [spec/decisions.md](spec/decisions.md), with its entries in [spec/decisions/](spec/decisions/), and the milestone plan lives in the repository. Issues are created from the plan.

## Guides

| Guide | About |
| --- | --- |
| [backend.md](guides/backend.md) | The Python side: package layout, settings, the data repository, health, logging |
| [database.md](guides/database.md) | Database accounts, sessions and transactions, user data and row-level security, migrations |
| [commands.md](guides/commands.md) | Writing user data with a command, and asking the user with a decision card |
| [api.md](guides/api.md) | The guard every route is behind, and live updates |
| [jobs-and-wakes.md](guides/jobs-and-wakes.md) | Jobs, routines and wakes, conditions and reminders, the update pause |
| [secrets-and-providers.md](guides/secrets-and-providers.md) | Using a secret, and reaching a user's accounts |
| [agent-runs.md](guides/agent-runs.md) | Agent runs and their tools |
| [calling-models.md](guides/calling-models.md) | Calling a model |
| [model-benchmark.md](guides/model-benchmark.md) | The model benchmark |
| [scripts.md](guides/scripts.md) | The script library |
| [frontend.md](guides/frontend.md) | Front-end conventions: structure, addresses, the API, formats, installing and offline, tests |
| [frontend-screens.md](guides/frontend-screens.md) | Adding a screen, a settings page, an onboarding step, a setup guide or a card |
| [frontend-styles.md](guides/frontend-styles.md) | Styles, tokens, modes, components, Markdown and the user's theme |
| [end-to-end.md](guides/end-to-end.md) | End-to-end journeys |
| [testing.md](guides/testing.md) | Which tests to write and how they run |
| [releasing.md](guides/releasing.md) | Releasing |
| [installing.md](guides/installing.md) | Installing |
| [connecting-an-agent.md](guides/connecting-an-agent.md) | Connecting another agent |

## Research

| File                                          | About                                                          |
| --------------------------------------------- | -------------------------------------------------------------- |
| [00-summary.md](research/00-summary.md)       | Summary of the competitor research; start here                 |
| [code-critique.md](research/code-critique.md) | Jess's spec compared with the code of nod, Hermes and OpenClaw |
| [themes.md](research/themes.md)               | Patterns across products and published research                |
| [nod.md](research/nod.md)                     | nod (n8n), including a source-code review                      |
| [gbrain-trial.md](research/gbrain-trial.md)   | GBrain tried beside a plain Postgres search, for the brain     |
| [hermes.md](research/hermes.md)               | Hermes Agent (Nous Research), including a source-code review   |
| [openclaw.md](research/openclaw.md)           | OpenClaw, including a source-code review                       |
| [dots.md](research/dots.md)                   | Dots (OpenAI)                                                  |
| [duet.md](research/duet.md)                   | Claude Duet (Anthropic), and OpenDuet / OpenMuse (CopilotKit)  |
| [grokbot.md](research/grokbot.md)             | Grok Bot (xAI)                                                 |
| [muse-town.md](research/muse-town.md)         | Meta Muse and Town, in brief                                   |
| [saner.md](research/saner.md)                 | Saner.ai                                                       |
| [others.md](research/others.md)               | Short profiles of other products                               |
| [google-setup.md](research/google-setup.md)   | Google scopes, OAuth apps, token expiry and terms              |
| [connecting-services.md](research/connecting-services.md) | MCP servers, web search and Google's meeting notes, on 28/12/26 |
| [home-route-spike.md](research/home-route-spike.md) | Tailscale and iron-proxy tried together, for going out from home |

Anonymized analyses of real setups:

| File                                                                                      | About                                                   |
| ----------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| [user-a-agent-second-brain.md](research/user-research/user-a-agent-second-brain.md)       | User A: agent and second brain                          |
| [user-b-system-audit.html](research/user-research/user-b-system-audit.html)               | User B: audit of an AI assistant setup                  |
| [user-b-interview.md](research/user-research/user-b-interview.md)                         | User B: interview on using an assistant                 |
| [user-c-hermes-setup-analysis.md](research/user-research/user-c-hermes-setup-analysis.md) | User C: Hermes setup, cited in the specs as [user-c §n] |
