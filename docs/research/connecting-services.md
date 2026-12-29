# Connecting services and searching the web: research for Jess

Researched 2026-12-28 from documentation only: nothing was registered and no account was used. It covers [tech §5.1, §5.2 and §5.4](../spec/technical/05-connectors.md). **It is a picture of one day**, to check that the design fits what exists. No name in it belongs in the code (D179).

## MCP servers on the web

| Service | Address | Sign-in | To know |
| - | - | - | - |
| Notion | `mcp.notion.com/mcp` | Registers itself, or a public client page | |
| Linear | `mcp.linear.app/mcp` | Registers itself, or a key | Has a read-only address |
| Todoist | `ai.todoist.net/mcp` | Registers itself, or a public client page | The redirect must be HTTPS |
| Granola | `mcp.granola.ai/mcp` | Registers itself, no key | Free plan: notes of the last 30 days, no transcripts, low hourly limits |
| Slack | `mcp.slack.com/mcp` | Only an app you register | |

- The MCP specification's order: a client known beforehand, a client described by a public page, dynamic registration, asking the user. Dynamic registration was deprecated on 2026-07-28 and stays for at least 12 months.
- A public page can't be offered by an instance that only a tailnet reaches.
- **Unknown:** whether each accepts a `ts.net` redirect. To be tried when building.
- Gateways also offer one MCP address for many services, with a key in a header.

## Local servers and configuration

Hermes takes stdio, streamable HTTP and the older SSE, from an `mcp_servers` configuration.

## Searching

- **Without any key:** tried on 28/12/26 from a home connection, one question. Asked plainly, one engine answered with results, and four refused or gave a page without any. `ddgs`, an open-source library that asks several engines, gave good results at once. From a server, more refusals are likely; not tried. Some engines' terms don't allow automatic searches.
- **OpenRouter** can search for any model with the normal key, for about $0.001 to $0.015 a request depending on the engine. It returns excerpts. Whole pages weren't confirmed.
- **SearXNG** runs on your own server without a key. Its JSON output must be turned on, and the engines behind it may block it for a while.

## Meeting notes from Google

- "Take notes for me" saves a document in the Drive of the meeting's **organizer**, attaches it to the calendar event and emails a link.
- `drive.meet.readonly` is described as "View Drive files created or edited by Google Meet" and is restricted. The Meet API also gives transcripts, for 30 days, and notes.
- **Unknown:** whether that scope covers Gemini's notes, on which plans, and with a Personal app.
- Folders: see [google-setup.md](google-setup.md#drive-folders).
