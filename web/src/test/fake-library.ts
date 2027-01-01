// A stand-in for the skills and scripts Jess learned, served beside its brain: their pages, the changes that wait, and
// what each write changes in them.

import type { Draft, ScriptPage, SkillDraft, SkillPage } from "@/routes/library/data";
import { fakeBrain } from "@/test/fake-brain";
import type { Answer } from "@/test/fakes";

const AT = "2026-12-12T10:00:00Z";
export const HOME = { id: "sp1", name: "Home", created_at: AT };
export const WORK = { id: "sp2", name: "Work", created_at: AT };

export const skillPage = (more: Partial<SkillPage> = {}): SkillPage => ({
  name: "write-a-quote",
  text: {
    description: "When a client asks for a quote",
    body: "1. Read the last two quotes\n2. Give one price",
  },
  file: "---\nname: write-a-quote\n---\n1. Read the last two quotes",
  version: "v1",
  edit: null,
  shipped: false,
  yours: false,
  changed_at: AT,
  uses: 11,
  failed: 2,
  last_used: AT,
  failing: false,
  parked: false,
  example: null,
  routines: [],
  scripts: [],
  versions: [],
  last_change: null,
  space_id: null,
  pinned: false,
  locked: false,
  ...more,
});

export const scriptPage = (more: Partial<ScriptPage> = {}): ScriptPage => ({
  name: "invoice_check",
  description: "Looks through new mail for invoices",
  code: "def check_invoices(since):\n    return []",
  tests: "def test_none(): ...",
  version: "v1",
  edit: null,
  asks_model: false,
  ran: 214,
  failed: 2,
  tests_count: 12,
  checked_at: AT,
  waits_for: [],
  routines: [{ routine: "invoices", name: "Check for new invoices" }],
  scripts: [],
  skills: [],
  rules: [],
  versions: [],
  last_change: null,
  space_id: null,
  pinned: false,
  locked: false,
  ...more,
});

export const draft = (more: Partial<Draft> = {}): Draft => ({
  id: "d1",
  kind: "skill",
  names: ["write-a-quote"],
  paths: ["prose/write-a-quote/SKILL.md"],
  why: "Marta wrote that prices without tax confuse her accounting.",
  different: "I give the price with and without tax",
  before: "€480",
  after: "€480, €571.20 with tax",
  from_outside: false,
  of_release: false,
  of_fix: false,
  space_id: null,
  created_at: AT,
  ...more,
});

interface Held {
  skills?: SkillPage[];
  scripts?: ScriptPage[];
  drafts?: Draft[];
  /** What a change to a skill makes different, by its id. */
  changes?: Record<string, SkillDraft>;
}

const written = (value: unknown) =>
  Response.json({ change_set_id: "c1", summary: "Changed it", value });
const gone = () => Response.json({ error: "not_found" }, { status: 404 });

/** `more`: the answers a test sets itself. */
export function fakeLibrary(held: Held, more: Record<string, Answer> = {}) {
  const state = {
    pages: new Map<string, SkillPage | ScriptPage>([
      ...(held.skills ?? []).map((each) => [`skills/${each.name}`, each] as const),
      ...(held.scripts ?? []).map((each) => [`scripts/${each.name}`, each] as const),
    ]),
    drafts: held.drafts ?? [],
    writes: [] as [string, unknown][],
  };
  const keyOf = (url: URL) => url.pathname.split("/").slice(3, 5).join("/");
  const all = (folder: string) => () =>
    Response.json(
      [...state.pages]
        .filter(([key]) => key.startsWith(`${folder}/`))
        .map(([, { name }]) => ({ name, description: "", in_use: true })),
    );
  const read: Answer = (url) => {
    const page = state.pages.get(keyOf(url));
    return page ? Response.json(page) : gone();
  };
  const change: Answer = (url, { method, body }) => {
    state.writes.push([`${method} ${url.pathname}`, body]);
    const page = state.pages.get(keyOf(url));
    if (!page) return gone();
    const next = { ...page, ...(body as object) };
    state.pages.set(keyOf(url), next);
    return written(next);
  };
  const answer: Answer = (url, { method, body }) => {
    state.writes.push([`${method} ${url.pathname}`, body]);
    state.drafts = state.drafts.filter(({ id }) => id !== url.pathname.split("/")[4]);
    return written(null);
  };
  const choices = (folder: string) =>
    Object.fromEntries(
      ["", "/pinned", "/locked", "/space"].map((what) => [
        `PUT /api/library/${folder}/*${what}`,
        change,
      ]),
    );
  const brain = fakeBrain([], {
    "GET /api/spaces": () => Response.json([HOME, WORK]),
    "GET /api/library/skills": all("skills"),
    "GET /api/library/scripts": all("scripts"),
    "GET /api/library/skills/*": read,
    "GET /api/library/scripts/*": read,
    "GET /api/library/drafts": () => Response.json(state.drafts),
    "GET /api/library/drafts/*/skill": (url) => {
      const found = held.changes?.[url.pathname.split("/")[4] ?? ""];
      return found ? Response.json(found) : gone();
    },
    "POST /api/library/drafts/*/use": answer,
    "POST /api/library/drafts/*/drop": answer,
    "POST /api/library/skills/*/go-back": change,
    "POST /api/library/scripts/*/go-back": change,
    ...choices("skills"),
    ...choices("scripts"),
    ...more,
  });
  return Object.assign(state, { brain });
}
