// A stand-in for Jess's chats: what each holds, what was asked of them, and the answers a test sets.

import type { Schemas } from "@/api/client";
import { picked } from "@/test/fake-models";
import { type Answer, serve } from "@/test/fakes";

type Chat = Schemas["ChatView"];
type Message = Schemas["MessageView"];

export const model = (
  id: string,
  name: string,
  read: number,
  written: number,
): Schemas["ModelView"] => ({
  place: "openrouter",
  model: id,
  name,
  context_tokens: 200_000,
  read_per_million: read,
  written_per_million: written,
  sees: true,
  tools: true,
});

const message = (id: string, more: Partial<Message>): Message => ({
  id,
  author: "you",
  text: "",
  pictures: [],
  pages: [],
  created_at: "2026-12-17T09:40:00Z",
  ended: null,
  reason: null,
  waits: false,
  over_limit: null,
  work: null,
  ...more,
});

export const you = (id: string, text: string, more: Partial<Message> = {}) =>
  message(id, { text, ...more });

/** Written by the agent the chat is of. */
export const theirs = (id: string, text: string) => message(id, { author: "agent", text });

export const said = (id: string, text: string, more: Partial<Message> = {}) =>
  message(id, { author: "jess", text, ended: "answer", ...more });

export const work = (more: Partial<Schemas["ReplyWork"]> = {}): Schemas["ReplyWork"] => ({
  run_id: "run",
  cost: "0.02",
  seconds: 14,
  models: [],
  change_set_id: null,
  opens: null,
  tools: [],
  background: false,
  prepared_at: null,
  ...more,
});

export const chat = (id: string, more: Partial<Chat> = {}): Chat => ({
  id,
  title: `Chat ${id}`,
  agent: null,
  model: null,
  guide: null,
  page: null,
  items: [],
  messages: [],
  replying: null,
  question: null,
  cards: [],
  approvals: [],
  connections: [],
  changed: [],
  work: [],
  made: null,
  together: null,
  ...more,
});

export const listed = (
  id: string,
  title: string,
  more: Partial<Schemas["ChatListed"]> = {},
): Schemas["ChatListed"] => ({
  id,
  title,
  agent: null,
  gist: "",
  state: null,
  together_until: null,
  updated_at: "2026-12-17T09:40:00Z",
  ...more,
});

export interface FakeChats {
  chats: Record<string, Chat>;
  list: Schemas["ChatListed"][];
  models: Schemas["ModelView"][];
  choices: Pick<Schemas["ChoicesView"], "main" | "cheap"> & { roles: unknown[] };
  /** What sending answers, each in turn; then a chat "started" is, or the message is in its chat. */
  sending: Response[];
  /** Each write: its method and path, then its body. */
  writes: [string, unknown][];
}

/** `more`: the API's other answers a test needs. */
export function fakeChats(held: Partial<FakeChats> = {}, more: Record<string, Answer> = {}) {
  const state: FakeChats = {
    chats: {},
    list: [],
    models: [
      model("cedar/large", "Cedar Large", 3, 15),
      model("cedar/small", "Cedar Small", 0.2, 1),
    ],
    choices: { main: [picked("cedar/large")], cheap: [picked("cedar/small")], roles: [] },
    sending: [],
    writes: [],
    ...held,
  };
  const write =
    (answer: (path: string[], body: unknown) => Response): Answer =>
    (url, { method, body }) => {
      state.writes.push([`${method} ${url.pathname}`, body]);
      return answer(url.pathname.split("/"), body);
    };
  const send = write((path) => {
    const id = path[3] ?? "started";
    state.chats[id] ??= chat(id);
    const sent = { chat_id: id, message_id: "sent", run_id: "run", waits: false, keys: [] };
    return state.sending.shift() ?? Response.json(sent);
  });
  const ok = write(() => Response.json({ change_set_id: "c1", summary: "Done", value: null }));
  serve({
    "GET /api/session": () => Response.json({ id: "s1" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: "en-GB" }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/chats": () => Response.json({ chats: state.list, next_offset: null }),
    "GET /api/chats/*": (url) => {
      const found = state.chats[url.pathname.split("/")[3] ?? ""];
      return found ? Response.json(found) : Response.json({ error: "not_found" }, { status: 404 });
    },
    "GET /api/models": () => Response.json(state.models),
    "GET /api/models/roles": () => Response.json(state.choices),
    "POST /api/chats": send,
    "POST /api/chats/*/messages": send,
    "PATCH /api/chats/*": ok,
    "DELETE /api/chats/*": write((path) => {
      state.chats = Object.fromEntries(
        Object.entries(state.chats).filter(([id]) => id !== path[3]),
      );
      return Response.json(null);
    }),
    "DELETE /api/chats/*/messages/*": write((path) => {
      const it = state.chats[path[3] ?? ""];
      if (it) it.messages = it.messages.filter(({ id }) => id !== path[5]);
      return Response.json(null);
    }),
    "POST /api/chats/*/work/*/stop": ok,
    "POST /api/runs/*/stop": ok,
    "POST /api/activity/*/undo": ok,
    ...more,
  });
  return state;
}
