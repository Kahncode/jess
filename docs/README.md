# Documentation

Where everything is.

| Folder                                  | Holds                                                                      | Read it                                          |
| --------------------------------------- | -------------------------------------------------------------------------- | ------------------------------------------------ |
| [spec/](spec/README.md)                 | The target design: features, technical spec, decisions, unspecced topics   | First; its README maps each topic to its section |
| [plan/](plan/00-implementation-plan.md) | Milestone order and scope: design gate D, then M0 to M21                   | To know when something is built                  |
| [brand/](brand/README.md)              | Voice guide and brandbook, with the brief for the logo and color           | Before writing UI text or public copy            |
| [design/](design/DESIGN.md)             | The design system: rules; values in `web/design/`, components in `web/src/` | Before designing or building UI                  |
| [guides/](guides/backend.md)            | How the code is written: which [tests](guides/testing.md) to write and how they run, the [backend](guides/backend.md) (with [secrets and providers](guides/secrets-and-providers.md), [agent runs and their tools](guides/agent-runs.md), [calling a model](guides/calling-models.md), [the model benchmark](guides/model-benchmark.md) and [the script library](guides/scripts.md)) and [front-end](guides/frontend.md) conventions (with [screens](guides/frontend-screens.md), [styles](guides/frontend-styles.md) and [end-to-end journeys](guides/end-to-end.md)), [releasing](guides/releasing.md), [installing](guides/installing.md) and [connecting another agent](guides/connecting-an-agent.md) | Before writing code                              |
| [as-built/](as-built/README.md)         | What is built so far, separate from the spec                               | To know what exists today                        |
| research/                               | Evidence behind the design, dated and not kept current. Never instructions | When the spec cites it                           |

Two conventions are deliberate here: reasons live in one log, [spec/decisions.md](spec/decisions.md), and the milestone plan lives in the repository. Issues are created from the plan.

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
