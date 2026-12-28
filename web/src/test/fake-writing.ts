// A stand-in for how you write: the page with its parts, the interview, and what was written to them.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Part = Schemas["PartView"];

export const EVERYWHERE = "00000000-0000-0000-0000-000000000000";

export function part(name: string, text: string, more: Partial<Part> = {}): Part {
  return {
    id: name,
    name,
    text,
    audience: "",
    channel: null,
    connection_id: null,
    people: [],
    companies: [],
    version: "1",
    ...more,
  };
}

export const everywhere = (text: string) => part("Everywhere", text, { id: EVERYWHERE });

export const interview = (
  more: Partial<Schemas["InterviewView"]> = {},
): Schemas["InterviewView"] => ({
  id: "i1",
  state: "open",
  emails: 30,
  problem: null,
  chat_id: "c1",
  begun_at: "2026-12-14T09:00:00Z",
  ...more,
});

export interface FakeWriting {
  parts: Part[];
  interview: Schemas["InterviewView"] | null;
  soFar: Schemas["InterviewSoFar"] | null;
  writes: [string, unknown][];
}

/** `starts`: what starting the interview, or going on with it, gives. */
export function fakeWriting(
  held: Partial<FakeWriting>,
  starts: () => Schemas["InterviewView"] = () => interview(),
) {
  const state: FakeWriting = { parts: [], interview: null, soFar: null, writes: [], ...held };
  const view = () => ({ cap: 40, most: 30, parts: state.parts });
  const saved = () => Response.json({ change_set_id: "c1", summary: "Changed it", value: view() });
  const change =
    (apply: (id: string, body: unknown) => Response): Answer =>
    (url, { method, body }) => {
      state.writes.push([`${method} ${url.pathname}`, body]);
      return apply(url.pathname.split("/")[4] ?? "", body);
    };
  const save = (id: string, text: string, base: string) => {
    const current = state.parts.find((each) => each.id === id);
    if (!current) return Response.json({ error: "part_not_found" }, { status: 404 });
    if (current.version !== base)
      return Response.json({ error: "part_changed", yours: text, current }, { status: 409 });
    const version = String(Number(base) + 1);
    state.parts = state.parts.map((each) => (each.id === id ? { ...each, text, version } : each));
    return saved();
  };
  const answers: Record<string, Answer> = {
    "GET /api/writing": () => Response.json(view()),
    "GET /api/writing/interview": () => Response.json(state.interview),
    "GET /api/writing/interview/so-far": () => Response.json(state.soFar),
    "POST /api/writing/interview": change(() => {
      state.interview = starts();
      return Response.json({ interview: state.interview, run_id: null });
    }),
    "PUT /api/writing/everywhere": change((_, body) => {
      const { text, base_version } = body as { text: string; base_version: string };
      return save(EVERYWHERE, text, base_version);
    }),
    "PUT /api/writing/parts/*": change((id, body) => {
      const { part: whole, base_version } = body as Schemas["ChangedPart"];
      return save(id, whole.text, base_version);
    }),
    "POST /api/writing/parts": change((_, body) => {
      const { name, text, ...more } = body as Schemas["NewPart"];
      state.parts = [...state.parts, part(name, text, more)];
      return saved();
    }),
    "DELETE /api/writing/parts/*": change((id) => {
      state.parts = state.parts.filter((each) => each.id !== id);
      return saved();
    }),
  };
  return { state, answers };
}
