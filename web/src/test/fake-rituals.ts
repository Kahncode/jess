// A Jess that holds rituals: it changes them as the API does, and keeps every write it was sent.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Ritual = Schemas["RitualListed"];
type Part = Schemas["RitualPartView"];
type Automation = Schemas["AutomationView"];

export const builtIn = (id: string, name: string, more: Partial<Part> = {}): Part => ({
  id,
  name,
  is_on: true,
  page_gone: false,
  part: { type: "built_in", kind: `tests.${id}`, settings: {} },
  ...more,
});

export const own = (id: string, name: string, words: string): Part => ({
  id,
  name,
  is_on: true,
  page_gone: false,
  part: { type: "own", name, words, kept_on: null },
});

/** The weekly review: it follows your hours, on Fridays at 16:00. */
export const review = (more: Partial<Ritual> = {}): Ritual => ({
  id: "review",
  routine: "rituals.review",
  is_on: true,
  shipped: "weekly_review",
  name: "Weekly review",
  schedule: { kind: "follows_hours", follows: "work_week_end" },
  answered: true,
  usual_at: new Date(2026, 11, 18, 16).toISOString(),
  parts: [
    builtIn("last", "Last week"),
    own("mood", "Emotional check-in", "Ask me how the week felt.\nOne question at a time."),
    builtIn("plan", "Plan my week"),
  ],
  ...more,
});

export const automationOf = (ritual: Ritual, more: Partial<Automation> = {}): Automation => ({
  kind: "routine",
  group: ritual.is_on ? "later" : "not_on_yet",
  name: ritual.name,
  routine: ritual.routine,
  condition_id: null,
  reminder_id: null,
  follow_id: null,
  item_id: null,
  space_id: null,
  next_at: ritual.is_on ? (ritual.usual_at ?? null) : null,
  last_result: null,
  paused: null,
  cost: 0,
  runs: [],
  uses: [],
  ...more,
});

export interface FakeRituals {
  rituals: Ritual[];
  /** What the next try gives. */
  tried: Omit<Schemas["TriedPart"], "run_id">;
  /** What the next saves are refused for. */
  refusals: string[];
  writes: [string, unknown][];
}

function viewOf(spec: Schemas["RitualSpec"], was: Ritual | undefined): Ritual {
  const parts = spec.parts.map(({ id, is_on, part }, i): Part => {
    const before = was?.parts.find((each) => each.id === id);
    const name = part.type === "own" ? part.name : (before?.name ?? part.kind);
    return { id: id ?? `new-${String(i)}`, name, is_on, page_gone: false, part };
  });
  const added = {
    id: "added",
    routine: "rituals.radded",
    is_on: false,
    shipped: null,
    usual_at: null,
  };
  return { ...(was ?? added), ...spec, parts };
}

export function ritualAnswers(fake: FakeRituals): Record<string, Answer> {
  const write =
    (how: (url: URL, body: unknown) => unknown): Answer =>
    (url, { method, body }) => {
      fake.writes.push([`${method} ${url.pathname}`, body]);
      const error = fake.refusals.shift();
      if (error) return Response.json({ error, detail: "" }, { status: 422 });
      const value = how(url, body);
      return Response.json({ change_set_id: "c1", summary: "Changed it", value });
    };
  const idOf = (url: URL) => decodeURIComponent(url.pathname.split("/").at(-1) ?? "");
  return {
    "GET /api/rituals": () => Response.json(fake.rituals),
    "GET /api/rituals/parts": () =>
      Response.json([
        { kind: "tests.last", label: "Last week", about: "Your objectives", settings: {} },
      ]),
    "POST /api/rituals": write((_, body) => {
      const made = viewOf(body as Schemas["RitualSpec"], undefined);
      fake.rituals = [...fake.rituals, made];
      return made;
    }),
    "PUT /api/rituals/*": write((url, body) => {
      const was = fake.rituals.find(({ id }) => id === idOf(url));
      const now = viewOf(body as Schemas["RitualSpec"], was);
      fake.rituals = fake.rituals.map((each) => (each === was ? now : each));
      return now;
    }),
    "POST /api/rituals/parts/try": (_, { body }) => {
      fake.writes.push(["try", body]);
      return Response.json({ run_id: "t1", state: "working", text: null, problem: null });
    },
    "GET /api/rituals/parts/tries/t1": () => Response.json({ run_id: "t1", ...fake.tried }),
  };
}
