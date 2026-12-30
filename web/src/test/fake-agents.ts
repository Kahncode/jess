// A stand-in for the keys of your other agents: those there are, and the secret each new one is given.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Page = Schemas["AgentKeyPage"];

export function agentKey(id: string, name: string, more: Partial<Page> = {}): Page {
  return {
    id,
    name,
    can_read: true,
    can_add: true,
    can_update: true,
    can_talk: false,
    trusted: false,
    space_ids: ["w"],
    ends_on: null,
    ended: false,
    most_a_month: null,
    last_used_at: null,
    created_at: "2026-12-02T08:00:00Z",
    lately: [],
    ...more,
  };
}

export interface FakeAgents {
  keys: Page[];
  secrets: string[];
  writes: [string, unknown][];
}

export function agentAnswers(fake: FakeAgents): Record<string, Answer> {
  const written = (value: unknown) =>
    Response.json({ change_set_id: "c1", summary: "Changed it", value });
  const shown = (key: Page | undefined) =>
    written({
      key,
      secret: fake.secrets.shift(),
      mcp_address: "https://jess.example.ts.net/mcp",
      api_address: "https://jess.example.ts.net/api/agent",
    });
  const idOf = (url: URL) => url.pathname.split("/")[3] ?? "";
  const find = (url: URL) => fake.keys.find(({ id }) => id === idOf(url));
  const recorded =
    (answer: (url: URL, body: unknown) => Response): Answer =>
    (url, { method, body }) => {
      fake.writes.push([`${method} ${url.pathname}`, body]);
      return answer(url, body);
    };
  return {
    "GET /api/agents": () => Response.json(fake.keys),
    "GET /api/agents/*": (url) =>
      Response.json(find(url) ?? null, { status: find(url) ? 200 : 404 }),
    "POST /api/agents": recorded((_, body) => {
      const { name, ...rest } = body as Partial<Page> & Pick<Page, "name">;
      const made = agentKey("made", name, rest);
      fake.keys = [...fake.keys, made];
      return shown(made);
    }),
    "POST /api/agents/*/replace": recorded((url) => shown(find(url))),
    "PATCH /api/agents/*": recorded((url, body) => {
      fake.keys = fake.keys.map((key) =>
        key.id === idOf(url) ? { ...key, ...(body as Partial<Page>) } : key,
      );
      return written(find(url));
    }),
    "DELETE /api/agents/*": recorded((url) => {
      fake.keys = fake.keys.filter(({ id }) => id !== idOf(url));
      return written(null);
    }),
  };
}
