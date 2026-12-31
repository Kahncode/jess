// What a routine's page reads and writes, over the routines of fake-routines.ts: the scripts, skills, tasks and brain
// pages it picks from.

import type { Schemas } from "@/api/client";
import { skillPage } from "./fake-library";
import { automationOf, type FakeRoutines, review, routineAnswers } from "./fake-routines";
import { serve } from "./fakes";
import { item } from "./items";

const TOTAL: Schemas["ScriptListed"] = {
  name: "bill_total",
  description: "Adds up bills",
  in_use: true,
  takes: {
    type: "object",
    required: ["most", "found"],
    properties: {
      most: { type: "integer", minimum: 1 },
      found: { type: "array", items: { type: "object" } },
    },
  },
};

export function serveRoutinesPage(held: Partial<FakeRoutines> = {}) {
  const fake: FakeRoutines = {
    routines: [review()],
    tried: { state: "shown", text: "How did the week feel?", problem: null },
    refusals: [],
    writes: [],
    ...held,
  };
  const spaces = [
    { id: "w", name: "Work", on: false },
    { id: "p", name: "Personal", on: true },
  ];
  serve({
    ...routineAnswers(fake),
    "GET /api/library/skills": () =>
      Response.json([skillPage()].map(({ name }) => ({ name, description: "When a client asks" }))),
    "GET /api/library/scripts": () => Response.json([TOTAL]),
    "GET /api/items": () =>
      Response.json({
        items: [item("hall", { title: "Book the hall" }), item("lamp")],
        next_offset: null,
      }),
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () =>
      Response.json({ shortcuts: {}, region_override: "GB", slow_burn_a_week: 1 }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/brain": () =>
      Response.json({
        core_facts: "Core facts.md",
        folders: [
          {
            path: "Journal",
            kind: "note",
            count: 1,
            pages: [{ path: "Journal/Template.md", name: "Template", kind: "note" }],
          },
        ],
      }),
    "GET /api/slow-burn/spaces": () => Response.json(spaces),
    "PUT /api/slow-burn/spaces/*": (url, { body }) => {
      fake.writes.push([url.pathname, body]);
      return Response.json({ change_set_id: "c2", summary: "Done", value: null });
    },
    "PATCH /api/settings": (_, { body }) => {
      fake.writes.push(["settings", body]);
      const value = { shortcuts: {}, region_override: "GB", ...(body as object) };
      return Response.json({ change_set_id: "c3", summary: "Done", value });
    },
    "GET /api/automations": () =>
      Response.json(fake.routines.map((routine) => automationOf(routine))),
    "POST /api/automations/routines/*/run-now": (url) => {
      fake.writes.push([url.pathname, undefined]);
      return Response.json({ change_set_id: null, summary: "Trying it once", value: null });
    },
  });
  return fake;
}
