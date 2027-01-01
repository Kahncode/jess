// A part of what you bring over, in the Inbox (features §4b): things skipped and taken back, questions answered in place,
// and what Keep is told.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { aTask, bringing, fakeImports, part, partCard } from "@/test/fake-imports";
import { fakeJess } from "@/test/fake-jess";
import { inboxTests, keysShown, press, tap } from "@/test/inbox";

type Detail = Schemas["ImportPartDetail"];
inboxTests();

const THINGS = [
  aTask("gate", "Fix the garden gate"),
  aTask("quote", "Compare boiler quotes"),
  aTask("test", "Test task", { outcome: "left_out", why: "It looks like a test" }),
  aTask("scan", "", {
    becomes: null,
    outcome: "left_out",
    paths: ["scans/scan.png"],
    why: "I can't read any words in this file",
  }),
];
const PAUSED = {
  id: "paused",
  title: 'What about the tasks marked "Paused"?',
  options: ["Keep them for someday", "Leave them out"],
  answer: null,
};

function inbox(more: Partial<Detail> = {}) {
  const asked = part("p", "Tasks", { state: "asked" });
  const detail: Detail = {
    ...asked,
    columns: [{ column: "Slot", read_as: "due" }],
    things: THINGS,
    questions: [],
    ...more,
  };
  const { state, answers } = fakeImports(
    {
      imports: [bringing()],
      parts: [asked, part("g", "Garden"), part("n", "Notes", { kind: "notes", not_yet: true })],
      details: { p: detail },
    },
    // "Leave them out" skips the second task
    (now, option) => ({
      ...now,
      things: now.things.map((each) =>
        option === 1 && each.id === "quote" ? { ...each, outcome: "skipped" } : each,
      ),
    }),
  );
  const { state: jess } = fakeJess([partCard("p")], answers);
  renderAt("/inbox");
  return { state, jess };
}

const answersOf = (jess: ReturnType<typeof inbox>["jess"]) =>
  jess.posted.map(({ body }) => body.answer);

it("adds only what is left once some are skipped and one left out is taken back", async () => {
  const { state, jess } = inbox();
  await screen.findByRole("heading", { name: "Add these 2 tasks?" });
  expect(screen.getByText("2 tasks from Notion")).toBeVisible();
  expect(screen.getByText("1 question. Part 1 of 12")).toBeVisible();
  expect(screen.getByText('Its "Slot"')).toBeVisible();
  expect(screen.getByText(/^1 part waits for you, 1 comes after/)).toBeVisible();

  tap("Skip Fix the garden gate");
  expect(screen.getByRole("button", { name: /^Add 1/ })).toBeVisible();
  fireEvent.click(screen.getByText("2 left out"));
  const left = within(screen.getByRole("list", { name: "Left out" }));
  // Jess made nothing of the picture: there is nothing to take back
  expect(left.getAllByRole("button")).toHaveLength(1);
  tap("Keep Test task");
  expect(screen.getByText("1 left out")).toBeVisible();
  // At once, while both are still being saved: Keep goes after them
  tap(/^Add 2/);
  await waitFor(() => {
    expect(answersOf(jess)).toEqual([{ template: "confirm", confirmed: true, left_out: ["gate"] }]);
  });
  expect(state.writes).toEqual([
    ["skipped gate", true],
    ["skipped test", false],
  ]);
});

it("changes the card in place when a question is answered, and never adds it by its keys", async () => {
  const { state, jess } = inbox({ questions: [PAUSED] });
  await screen.findByRole("heading", { name: PAUSED.title });
  expect(keysShown()).toEqual(["1", "2"]);
  press("2");
  await screen.findByRole("heading", { name: "Add this task?" });
  await waitFor(() => {
    expect(screen.queryByRole("heading", { name: PAUSED.title })).toBeNull();
  });
  expect(state.writes).toEqual([["answered paused", 1]]);
  expect(screen.getByRole("button", { name: "Keep Compare boiler quotes" })).toBeVisible();
  press("1");
  expect(jess.posted).toEqual([]);
  tap("Skip this part");
  await waitFor(() => {
    expect(answersOf(jess)).toEqual([{ template: "confirm", confirmed: false }]);
  });
});

it("shows a few of 400 things, then all of them, with the keyboard on the first new one", async () => {
  const things = Array.from({ length: 400 }, (_, i) => aTask(`t${String(i)}`, `Task ${String(i)}`));
  inbox({ things });
  await screen.findByRole("heading", { name: "Add these 400 tasks?" });
  expect(screen.getAllByRole("listitem")).toHaveLength(6);
  tap("Show the 394 others");
  expect(screen.getAllByRole("listitem")).toHaveLength(400);
  expect(screen.getByRole("button", { name: "Skip Task 6" })).toHaveFocus();
});

it("takes back a skip that couldn't be saved, and adds nothing then", async () => {
  const { state, jess } = inbox();
  await screen.findByRole("heading", { name: "Add these 2 tasks?" });
  state.details.p = undefined as unknown as Detail;
  // Answered elsewhere meanwhile: Jess refuses it
  const fetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    input instanceof Request && input.method === "PUT"
      ? Promise.resolve(Response.json({ error: "not_asked" }, { status: 409 }))
      : fetch(input, init);
  tap("Skip Fix the garden gate");
  tap(/^Add 1/);
  await screen.findByText("I couldn't save that. Try again.");
  await screen.findByRole("button", { name: /^Add 2/ });
  await act(() => Promise.resolve());
  expect(jess.posted).toEqual([]);
});

it("says what a job and its script become, by what they do, and when the routine runs", async () => {
  const written = { does: "Reads the price on a page", update: false, changed_in_jess: false };
  const schedule = { kind: "at_time" as const, at: "09:00:00", days: [0], monthly: false };
  inbox({
    kind: "work",
    things: [
      aTask("s", "", { becomes: { kind: "script", name: "read_price", tools: [], ...written } }),
      aTask("r", "", {
        becomes: {
          kind: "routine",
          name: "Price watch",
          does: "Tells you when a price falls",
          schedule,
          parts: [],
          changed_in_jess: false,
        },
      }),
    ],
  });
  await screen.findByRole("heading", { name: "Add these 2 things?" });
  expect(screen.getByRole("button", { name: "Skip Reads the price on a page" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Skip Price watch" })).toBeVisible();
  expect(
    screen.getByText(/^A routine, off until you try it · Mon 09:00.* · Tells you/),
  ).toBeVisible();
  expect(screen.queryByText(/read_price/)).toBeNull();
});
