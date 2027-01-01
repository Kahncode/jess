// A stand-in for Jess's imports: what a chat brought over, its files as they arrive, its parts, and what is in each.

import type { Schemas } from "@/api/client";
import { card } from "@/test/fake-jess";
import type { Answer } from "@/test/fakes";

type Import = Schemas["ImportView"];
type Part = Schemas["ImportPartView"];
type Detail = Schemas["ImportPartDetail"];
type Thing = Detail["things"][number];

export const bringing = (more: Partial<Import> = {}): Import => ({
  id: "i",
  chat_id: "c",
  source: "Notion",
  from_app: false,
  state: "ready",
  failure: null,
  why: null,
  dump: "there",
  created_at: "2026-12-17T09:41:00Z",
  read_at: null,
  deleted_at: null,
  compared: { new: 3 },
  left_out: 0,
  undecided: 3,
  going: "parts",
  stuck: null,
  stuck_why: null,
  ...more,
});

export const part = (id: string, title: string, more: Partial<Part> = {}): Part => ({
  id,
  import_id: "i",
  kind: "tasks",
  title,
  not_yet: false,
  state: "waiting",
  pieces: 3,
  failure: null,
  why: null,
  answer: null,
  answered_at: null,
  ...more,
});

export const aTask = (id: string, title: string, more: Partial<Thing> = {}): Thing => ({
  id,
  paths: ["tasks.csv"],
  becomes: {
    kind: "task",
    title,
    notes: "",
    someday: false,
    labels: [],
    steps: [],
    another: false,
    update: false,
    changed_in_jess: false,
  },
  making: null,
  missing: null,
  there: null,
  why: "It is open there",
  outcome: "proposed",
  ...more,
});

export const partCard = (id: string, more: Partial<Schemas["ImportPartBeside"]> = {}) =>
  card(
    `card-${id}`,
    {
      template: "confirm",
      title: 'Keep "Tasks"?',
      line: null,
      yes_label: "Keep",
      no_label: "Skip",
    },
    {
      kind: "imports.part",
      matter_key: `import_part:${id}`,
      beside: {
        kind: "import_part",
        import_id: "i",
        part_id: id,
        source: "Notion",
        part_kind: "tasks",
        title: "Tasks",
        proposed: 2,
        skipped: 0,
        left_out: 1,
        questions: 1,
        number: 1,
        of: 12,
        ...more,
      },
    },
  );

export interface FakeImports {
  imports: Import[];
  parts: Part[];
  details: Record<string, Detail>;
  files: Schemas["FileView"][];
  writes: [string, unknown][];
  /** Each piece that arrived: its offset. */
  offsets: number[];
}

const missing = () => Response.json({ error: "not_found" }, { status: 404 });
const written = (value: unknown) =>
  Response.json({ change_set_id: "c1", summary: "Answered", value });

/** `answered`: what each question's answer makes of its part. */
export function fakeImports(
  held: Partial<FakeImports> = {},
  answered: (detail: Detail, option: number) => Detail = (detail) => detail,
): { state: FakeImports; answers: Record<string, Answer> } {
  const state: FakeImports = {
    imports: [],
    parts: [],
    details: {},
    files: [],
    writes: [],
    offsets: [],
    ...held,
  };
  const change = (more: Partial<Import>) => {
    state.imports = state.imports.map((each) => ({ ...each, ...more }));
    return state.imports[0];
  };
  const answers: Record<string, Answer> = {
    "GET /api/imports": () => Response.json(state.imports),
    "GET /api/imports/*": () => Response.json(state.imports[0]),
    "GET /api/imports/*/files": () => Response.json(state.files),
    "GET /api/imports/*/parts": () => Response.json(state.parts),
    "GET /api/imports/parts/*": (url) => {
      const found = state.details[url.pathname.split("/").at(-1) ?? ""];
      return found ? Response.json(found) : missing();
    },
    "POST /api/imports": (_, { body }) => {
      state.writes.push(["POST /api/imports", body]);
      const { source, files } = body as Schemas["NewImport"];
      state.imports = [bringing({ source, state: "uploading", going: null })];
      state.files = files.map((file, i) => ({ ...file, number: i + 1, received: 0 }));
      return written(state.imports[0]);
    },
    "PUT /api/imports/*/files/*": (url, { body }) => {
      const file = state.files.find(({ number }) => String(number) === url.pathname.split("/")[5]);
      if (!file) return missing();
      const offset = Number(url.searchParams.get("offset"));
      state.offsets.push(offset);
      if (offset !== file.received)
        return Response.json({ error: "wrong_offset", received: file.received }, { status: 409 });
      file.received += String(body).length;
      const whole = state.files.every((each) => each.received === each.size_bytes);
      if (whole) change({ state: "ready" });
      return written({ received: file.received, state: whole ? "reading" : "uploading" });
    },
    "POST /api/imports/*/going": (_, { body }) => {
      state.writes.push(["going", body]);
      const { do: what } = body as Schemas["GoAsked"];
      return written(change({ going: what === "pause" ? "paused" : "parts" }));
    },
    "DELETE /api/imports/*/dump": () => {
      state.writes.push(["delete", null]);
      return written(change({ dump: "deleted" }));
    },
    "PUT /api/imports/things/*/skipped": (url, { body }) => {
      const id = url.pathname.split("/")[4] ?? "";
      const { skipped } = body as Schemas["ThingSkipped"];
      state.writes.push([`skipped ${id}`, skipped]);
      for (const [key, detail] of Object.entries(state.details))
        state.details[key] = {
          ...detail,
          things: detail.things.map((each) =>
            each.id === id ? { ...each, outcome: skipped ? "skipped" : "proposed" } : each,
          ),
        };
      return written(null);
    },
    "POST /api/imports/questions/*/answer": (url, { body }) => {
      const id = url.pathname.split("/")[4] ?? "";
      const { option } = body as Schemas["ImportAnswer"];
      state.writes.push([`answered ${id}`, option]);
      const [key, detail] =
        Object.entries(state.details).find(([, each]) =>
          each.questions.some((question) => question.id === id),
        ) ?? [];
      if (!key || !detail) return missing();
      const questions = detail.questions.map((each) =>
        each.id === id ? { ...each, answer: option } : each,
      );
      state.details[key] = answered({ ...detail, questions }, option);
      return written(state.details[key]);
    },
  };
  return { state, answers };
}
