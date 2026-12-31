import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import {
  automationOf,
  builtIn,
  type FakeRoutines,
  own,
  review,
  routineAnswers,
} from "@/test/fake-routines";
import { fakeEventSource, serve } from "@/test/fakes";
import { skillPage } from "@/test/fake-library";
import { item } from "@/test/items";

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

function jess(held: Partial<FakeRoutines> = {}) {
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

beforeEach(() => {
  fakeEventSource();
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => {
  fireEvent.click(button(name));
};
const type = (label: string, value: string) => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};
const order = () =>
  screen
    .getAllByRole("button", { name: /^Move .* up$/ })
    .map((each) => each.getAttribute("aria-label")?.slice(5, -3));

it("moves a part and keeps the focus on it, turns parts off, and says when none is left", async () => {
  const fake = jess();
  renderAt("/automations");
  expect(await screen.findByText(/^Two hours before .* ends: Fridays 16:00\./)).toBeInTheDocument();
  expect(await screen.findByText("Your objectives")).toBeInTheDocument();

  press("Move Last week down");
  await waitFor(() => {
    expect(order()).toEqual(["Emotional check-in", "Last week", "Plan my week"]);
  });
  expect(button("Move Last week down")).toHaveFocus();
  press("Move Last week down");
  // At the end, only up is left
  await waitFor(() => {
    expect(button("Move Last week up")).toHaveFocus();
  });

  for (const name of ["Last week", "Emotional check-in", "Plan my week"])
    fireEvent.click(screen.getByRole("switch", { name }));
  expect(await screen.findByText(/^Every part is off, so it doesn't run/)).toBeInTheDocument();
  expect(fake.routines[0]?.parts.map((part) => part.is_on)).toEqual([false, false, false]);
  expect(screen.queryByRole("button", { name: "Run now" })).toBeNull();
});

it("shows what a part gives before it is saved, keeps its lines, and names what is refused", async () => {
  const fake = jess({ refusals: ["no_place_marked"] });
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "Edit Emotional check-in" }));

  const words = 'Ask me <img src=x onerror="x()">\n\nThen stop.';
  type("What you want", words);
  fireEvent.click(screen.getByRole("switch", { name: "Keep what comes out of it" }));
  await screen.findByRole("option", { name: "Template" });
  type("Template", "Journal/Template.md");
  press("Try it now");
  expect(await screen.findByText("How did the week feel?")).toBeInTheDocument();
  const part = {
    type: "own",
    name: "Emotional check-in",
    words,
    kept_on: { page: "Journal/Template.md", new: "each_week" },
  };
  expect(fake.writes).toEqual([["try", part]]);

  press("Save");
  expect(await screen.findByText(/has no part marked for me/)).toBeInTheDocument();
  press("Save");
  await screen.findByRole("button", { name: "In your words" });
  expect(fake.routines[0]?.parts[1]?.part).toEqual(part);
  expect(screen.getByText(/Yours: "Ask me <img/)).toBeInTheDocument();
  expect(document.querySelector("img[src=x]")).toBeNull();
});

it("asks before words not saved are lost", async () => {
  const money = review({
    shipped: null,
    id: "money",
    runs_as: "routines.rmoney",
    name: "Money",
    parts: [own("spent", "Spending", "Go through it with me")],
  });
  jess({ routines: [review(), money] });
  const { router } = renderAt("/automations?open=routine:routines.review");
  fireEvent.click(await screen.findByRole("button", { name: "In your words" }));
  type("What you want", "Push me a little");

  press(/^Money/);
  const asked = await screen.findByRole("dialog", { name: "Leave without saving?" });
  fireEvent.click(within(asked).getByRole("button", { name: "Stay here" }));
  expect(screen.getByLabelText("What you want")).toHaveValue("Push me a little");

  press("Leave it");
  fireEvent.click(await screen.findByRole("button", { name: "Leave it unsaved" }));
  await screen.findByRole("button", { name: "In your words" });
  press(/^Money/);
  await screen.findByRole("region", { name: "Money" });
  expect(router.state.location.search).toEqual({ open: "routine:routines.rmoney" });
});

it("can't delete a routine while a part of it is being written", async () => {
  const parts = [own("spent", "Spending", "Go through it with me")];
  jess({ routines: [review({ shipped: null, is_on: false, parts })] });
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "In your words" }));
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();

  press("Leave it");
  await screen.findByRole("button", { name: "In your words" });
  expect(button("Delete")).toBeInTheDocument();
});

it("adds a routine with a part and a time, runs it once and opens it, off until then", async () => {
  const fake = jess();
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "Add a routine" }));
  await screen.findByRole("region", { name: "A routine of your own" });
  type("Name", "Look at money");
  type("Every", "first:5");
  press("Try it now");
  expect(await screen.findByText("Add a part first, and leave it on.")).toBeInTheDocument();

  press("In your words");
  const part = within(screen.getByRole("form", { name: "A part of your own" }));
  fireEvent.change(part.getByLabelText("Name"), { target: { value: "Spending" } });
  type("What you want", "Go through my list");
  press("Save");
  press("Try it now");

  const pane = await screen.findByRole("region", { name: "Look at money" });
  expect(within(pane).getByText(/^Not yet\. It stays off/)).toBeInTheDocument();
  await waitFor(() => {
    expect(fake.writes.at(-1)?.[0]).toBe("/api/automations/routines/routines.radded/run-now");
  });
  expect(fake.writes[0]?.[1]).toMatchObject({
    name: "Look at money",
    schedule: { kind: "at_time", at: "10:00", days: [5], monthly: true },
    parts: [{ is_on: true, part: { name: "Spending", words: "Go through my list" } }],
  });
});

it("builds one that starts on a meeting, with a script and what it is given, and tries it", async () => {
  const fake = jess();
  renderAt("/automations?open=new");
  await screen.findByRole("region", { name: "A routine of your own" });
  type("Name", "After a call");
  press("When something happens");
  press("Try it now");
  expect(await screen.findByText("Choose what starts it.")).toBeInTheDocument();
  press("A meeting ends");
  type("Only with", "Northwind");

  press("A skill or a script");
  fireEvent.click(await screen.findByRole("button", { name: /^Bill total/ }));
  type("Most", "3");
  press("Save");
  press("Something I already do");
  // Given nothing, it is added at once
  fireEvent.click(await screen.findByRole("button", { name: /^Last week/ }));
  await waitFor(() => {
    expect(order()).toEqual(["Bill total", "Last week"]);
  });
  press("Try it now");

  await screen.findByRole("region", { name: "After a call" });
  await waitFor(() => {
    expect(fake.writes.at(-1)?.[0]).toBe("/api/automations/routines/routines.radded/run-now");
  });
  expect(fake.writes[0]?.[1]).toEqual({
    name: "After a call",
    answered: false,
    schedule: {
      kind: "when_happens",
      event: { on: "meeting_ended", who: "Northwind", project_id: null },
    },
    parts: [
      { is_on: true, part: { type: "script", script: "bill_total", settings: { most: 3 } } },
      { is_on: true, part: { type: "built_in", kind: "tests.last", settings: {} } },
    ],
  });
});

it("starts one on a task you pick, and takes a part out with the focus on the next", async () => {
  const fake = jess();
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "When something happens" }));
  press("Something I describe");
  await screen.findByRole("button", { name: "lamp" });
  type("Which task", "HALL");
  expect(screen.queryByRole("button", { name: "lamp" })).toBeNull();
  press("Book the hall");
  expect(button("Change it")).toHaveFocus();
  press("Save what starts it");
  await waitFor(() => {
    expect(fake.routines[0]?.schedule).toEqual({
      kind: "when_happens",
      event: {
        on: "condition",
        condition: { kind: "items.status", item_id: "hall", status: "done" },
      },
    });
  });

  press("Remove Last week");
  await waitFor(() => {
    expect(button("Remove Emotional check-in")).toHaveFocus();
  });
  expect(order()).toEqual(["Emotional check-in", "Plan my week"]);
});

it("gives a routine a time of its own, and sets what you never get to on the review", async () => {
  const fake = jess();
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "At a time I set" }));
  type("At", "09:30");
  press("Save the time");
  await screen.findByRole("option", { name: "Friday", selected: true });
  await waitFor(() => {
    expect(fake.routines[0]?.schedule).toEqual({
      kind: "at_time",
      at: "09:30",
      days: [4],
      monthly: false,
    });
  });

  fireEvent.click(await screen.findByRole("switch", { name: "In Work" }));
  const many = screen.getByRole("textbox", { name: "How many a week" });
  fireEvent.change(many, { target: { value: "9" } });
  fireEvent.blur(many);
  expect(await screen.findByText("Type a number from 1 to 7.")).toBeInTheDocument();
  fireEvent.change(many, { target: { value: "2" } });
  fireEvent.blur(many);
  await waitFor(() => {
    expect(fake.writes.slice(1)).toEqual([
      ["/api/slow-burn/spaces/w", { on: true }],
      ["settings", { slow_burn_a_week: 2 }],
    ]);
  });
});

it("shows a routine that starts on something, and its script and skill", async () => {
  const uses = (id: string, name: string, part: Schemas["RoutinePartView"]["part"]) =>
    builtIn(id, name, { part, part_gone: id === "total" });
  jess({
    routines: [
      review({
        name: "After a call",
        shipped: null,
        usual_at: null,
        schedule: {
          kind: "when_happens",
          event: { on: "meeting_ended", who: "Northwind", project_id: null },
        },
        parts: [
          uses("notes", "Meeting notes", { type: "skill", skill: "meeting-notes", settings: {} }),
          uses("total", "Total", { type: "script", script: "total", settings: {} }),
        ],
      }),
    ],
  });
  renderAt("/automations");
  expect(await screen.findByLabelText("Only with")).toHaveValue("Northwind");
  expect(screen.getByText("A skill")).toBeInTheDocument();
  expect(screen.getByText("A script that isn't in use")).toBeInTheDocument();
});
