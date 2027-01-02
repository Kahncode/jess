// A stand-in for Jess's brain: its pages, what each write changes in them, and the answer a test sets.

import type { Schemas } from "@/api/client";
import { type Answer, serve } from "@/test/fakes";

type Page = Schemas["PageView"];

export const fact = (
  text: string,
  confidence: Schemas["Confidence"],
  source: string | null = null,
): Schemas["FactView"] => ({ text, confidence, source, on: "2026-12-10" });

export const CORE = "Core facts.md";
export const CONTOSO = "companies/Contoso.md";

export const page = (path: string, more: Partial<Page> = {}): Page => ({
  path,
  name: (path.split("/").at(-1) ?? "").replace(".md", ""),
  kind: path.startsWith("companies/") ? "company" : "note",
  summary: "",
  text: "",
  version: "v1",
  cap: null,
  facts: [],
  conflicts: [],
  links: [],
  linked_from: [],
  history: [],
  ...more,
});

const named = ({ path, name, kind }: Page) => ({ path, name, kind });
const refused = (status: number, body: object) => Response.json(body, { status });

/** `more`: the API's other answers a test needs. */
export function fakeBrain(pages: Page[], more: Record<string, Answer> = {}) {
  const state = {
    pages: new Map(
      [page(CORE, { kind: "core", cap: 2000, text: "a".repeat(500) }), ...pages].map((each) => [
        each.path,
        each,
      ]),
    ),
    /** The words a file holds are searched in its text. */
    embeddings: [] as Schemas["PickView"][],
    writes: [] as [string, unknown][],
    asked: [] as string[],
    answer: null as Schemas["AnswerView"] | null,
  };
  const put = (next: Page) => {
    state.pages.set(next.path, next);
    return Response.json({ change_set_id: "c1", summary: `Changed ${next.name}`, value: next });
  };
  const write =
    (answer: (body: never) => Response): Answer =>
    (url, { method, body }) => {
      state.writes.push([`${method} ${url.pathname}`, body]);
      return answer(body as never);
    };
  const facts = (change: (facts: Page["facts"], text: string) => Page["facts"]) =>
    write(({ path, text }: { path: string; text: string }) => {
      const now = state.pages.get(path) ?? page(path);
      return put({ ...now, facts: change(now.facts, text) });
    });
  const folder = (path: string, kind: Schemas["PageKind"]) => {
    const held = [...state.pages.values()].filter((each) => each.path.startsWith(`${path}/`));
    return { path, kind, count: held.length, pages: held.map(named) };
  };
  serve({
    "GET /api/session": () => Response.json({ id: "s1" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: "en-GB" }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/models/roles": () =>
      Response.json({
        main: [],
        cheap: [],
        roles: [{ role: "embeddings", follows: null, own: state.embeddings }],
      }),
    "GET /api/brain": () =>
      Response.json({
        core_facts: CORE,
        folders: [folder("companies", "company"), folder("notes", "note")],
      }),
    "GET /api/brain/page": (url) => {
      const found = state.pages.get(url.searchParams.get("path") ?? "");
      return found ? Response.json(found) : refused(404, { error: "page_not_found" });
    },
    "GET /api/brain/page/history": () =>
      Response.json([{ id: "h1", at: "2026-12-10T10:00:00Z", summary: "Added a fact" }]),
    "GET /api/brain/search": (url) => {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const found = [...state.pages.values()].filter(({ text }) => text.toLowerCase().includes(q));
      const results = found.map((each) => ({ ...named(each), passage: each.text, score: 1 }));
      return Response.json({ way: "files", results });
    },
    "GET /api/brain/answer": (url) => {
      state.asked.push(url.searchParams.get("q") ?? "");
      return Response.json(state.answer);
    },
    "POST /api/brain/page/facts/confirm": facts((all, text) =>
      all.map((each) => (each.text === text ? { ...each, confidence: "stated" } : each)),
    ),
    "POST /api/brain/page/facts/forget": facts((all, text) =>
      all.filter((each) => each.text !== text),
    ),
    "POST /api/brain/page/facts/choose": write(({ conflict_id, right }: Schemas["ChooseFact"]) => {
      const now = [...state.pages.values()].find(({ conflicts }) =>
        conflicts.some(({ id }) => id === conflict_id),
      );
      if (!now) return refused(404, { error: "conflict_not_found" });
      const asked = now.conflicts.find(({ id }) => id === conflict_id)?.facts ?? [];
      const wrong = asked.filter(({ text }) => right.length && !right.includes(text));
      return put({
        ...now,
        conflicts: now.conflicts.filter(({ id }) => id !== conflict_id),
        facts: now.facts
          .filter(({ text }) => !wrong.some((each) => each.text === text))
          .map((each) => (right.includes(each.text) ? { ...each, confidence: "stated" } : each)),
      });
    }),
    "PUT /api/brain/page": write(({ path, text, base_version }: Schemas["SavePage"]) => {
      const now = state.pages.get(path) ?? page(path);
      if (base_version !== now.version) return refused(409, { error: "page_changed" });
      if (now.cap !== null && text.length > now.cap)
        return refused(422, { error: "too_long", length: text.length, cap: now.cap });
      return put({ ...now, text, version: `${now.version ?? ""}+` });
    }),
    "POST /api/brain/pages": write(({ name, text }: Schemas["CreatePage"]) =>
      put(page(`notes/${name}.md`, { text })),
    ),
    "POST /api/activity/*/undo": () => Response.json({ change_set_id: "c2", summary: "Undone" }),
    ...more,
  });
  return state;
}
