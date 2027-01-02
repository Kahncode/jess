import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { ASKED, goal } from "@/test/fake-goals";
import { card } from "@/test/fake-jess";
import { type Answer, FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

const NOW = new Date("2026-12-17T12:00:00Z");
type Goal = Schemas["GoalDetail"];

const reading = (day: string, value: number): Goal["readings"][number] => ({
  read_at: `${day}T12:00:00Z`,
  value,
  source: "you",
});
const AT_FOUR: Partial<Goal> & Pick<Goal, "readings"> = {
  value: 4,
  start: 4,
  should_be: 4,
  going: "on_track",
  read_at: "2026-11-17T12:00:00Z",
  readings: [reading("2026-11-17", 4)],
};

/** One goal in the items and the goals, as Jess has it: `held.goal`. */
function show(first: Goal, more: (held: { goal: Goal }) => Record<string, Answer> = () => ({})) {
  const held = { goal: first };
  const fake = new FakeItems([item("g1", { title: "Run 10 km", preset: "goal" })]);
  serve(
    fake.routes({
      "GET /api/goals": () => Response.json([held.goal]),
      "GET /api/goals/*": () => Response.json(held.goal),
      ...more(held),
    }),
  );
  return { held, fake };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("moves the number and the chart with a reading, says it is behind, and undoes it", async () => {
  const before = goal("g1", AT_FOUR);
  const [sent, undone] = [vi.fn(), vi.fn()];
  show(before, (held) => ({
    "POST /api/goals/*/readings": (_, { body }) => {
      sent(body);
      held.goal = {
        ...before,
        value: 4.5,
        should_be: 6,
        going: "behind",
        readings: [reading("2026-12-17", 4.5), ...before.readings],
      };
      return Response.json({ change_set_id: "r1", summary: "Added a reading", value: {} });
    },
    "POST /api/activity/r1/undo": () => {
      undone();
      held.goal = before;
      return Response.json({ change_set_id: "u1", summary: "Undone", value: null });
    },
  }));
  renderAt("/projects/g1");

  const progress = await screen.findByRole("region", { name: "Progress" });
  expect(
    await within(progress).findByRole("img", { name: /^Longest run, in km: 4 km now/ }),
  ).toBeVisible();
  fireEvent.click(within(progress).getByRole("button", { name: "Add a reading" }));
  fireEvent.change(screen.getByLabelText("Longest run, in km"), { target: { value: "4.5" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(
    await within(progress).findByRole("img", { name: /4\.5 km now, .*Behind: 4\.5 km, and 6 km/ }),
  ).toBeVisible();
  expect(screen.getByText("Behind: 4.5 km, and 6 km by now")).toBeVisible();
  expect(within(progress).getAllByRole("listitem")).toHaveLength(2);
  expect(sent).toHaveBeenCalledWith({ value: 4.5, at: null });

  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  await waitFor(() => {
    expect(undone).toHaveBeenCalled();
  });
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["measure_readings"] });
  });
  expect(await screen.findByText("On track")).toBeVisible();
});

it("shows each reading once when a past day is given again", async () => {
  const twice = [reading("2026-12-05", 5), reading("2026-12-01", 4.5), reading("2026-12-01", 4)];
  const { held } = show(goal("g1", { ...AT_FOUR, readings: twice }));
  renderAt("/projects/g1");
  const progress = await screen.findByRole("region", { name: "Progress" });
  expect(await within(progress).findAllByRole("listitem")).toHaveLength(3);

  held.goal = { ...held.goal, readings: [...twice, reading("2026-11-20", 3)] };
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["measure_readings"] });
  });
  expect(await within(progress).findByText(/: 3 km$/)).toBeInTheDocument();
  expect(within(progress).getAllByRole("listitem")).toHaveLength(4);
});

it("asks on its page how to measure a goal with no number, as the Inbox does", async () => {
  const question = card(
    "c1",
    {
      template: "choose",
      title: "How do I know “Run 10 km” is going well?",
      line: "Every goal needs a number, so I can tell you when it falls behind.",
      options: [{ key: "way-1", label: "Longest run, to 10 km", suggested: true }],
    },
    { kind: "goals.measure", matter_key: "goals.measure:g1" },
  );
  const other = card(
    "c2",
    { ...question.payload, title: "Another goal?" },
    {
      matter_key: "goals.measure:g2",
    },
  );
  show(goal("g1", { measure: null, target: 100, nothing_serves: true }), () => ({
    "GET /api/decisions": () =>
      Response.json({ today: [], this_week: [question, other], no_rush: [] }),
  }));
  renderAt("/projects/g1");

  expect(await screen.findByText("How do I know “Run 10 km” is going well?")).toBeVisible();
  expect(screen.getByText("Longest run, to 10 km")).toBeVisible();
  expect(screen.queryByText("Another goal?")).toBeNull();
  expect(screen.getByText("No number yet")).toBeVisible();
});

it("changes the measure among the facts", async () => {
  const sent = vi.fn();
  show(goal("g1", AT_FOUR), (held) => ({
    "PUT /api/goals/*/measure": (_, { body }) => {
      sent(body);
      held.goal = { ...held.goal, target: 12 };
      return Response.json({ change_set_id: "m1", summary: "Changed it", value: {} });
    },
  }));
  renderAt("/projects/g1");

  fireEvent.click(await screen.findByRole("button", { name: "Change the measure" }));
  fireEvent.change(screen.getByLabelText("To"), { target: { value: "12" } });
  expect(screen.queryByText(/its readings start again/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("12 km by 15/02/27", { selector: "dd" })).toBeVisible();
  expect(sent).toHaveBeenCalledWith({
    name: "Longest run",
    unit: "km",
    start: null,
    target: 12,
    method: "asked",
    asked_every: "weekly",
  });
});

it("adds a goal with its date and its measure", async () => {
  const sent = vi.fn();
  const { fake } = show(goal("g1"), () => ({
    "PUT /api/goals/*/measure": (url, { body }) => {
      sent(url.pathname, body);
      return Response.json({ change_set_id: "m1", summary: "Set it", value: {} });
    },
  }));
  renderAt("/projects");

  fireEvent.click(await screen.findByRole("button", { name: "Add" }));
  fireEvent.click(screen.getByRole("button", { name: "Goal" }));
  const type = (label: string, value: string) => {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  };
  type("Name", "Save for the trip");
  type("By", "2027-08-01");
  fireEvent.click(screen.getByRole("button", { name: /^Measure/ }));
  type("What counts", "Saved");
  type("To", "6000");
  type("In", "€");
  fireEvent.submit(screen.getByRole("form", { name: "Add" }));

  await waitFor(() => {
    expect(sent).toHaveBeenCalledWith(
      "/api/goals/new-1/measure",
      expect.objectContaining({ name: "Saved", unit: "€", target: 6000, method: "asked" }),
    );
  });
  expect(fake.sent[0]?.body).toMatchObject({ preset: "goal", due: "2027-08-01" });
});

it("says in the list, in words, that a goal is behind", async () => {
  show(goal("g1", { ...AT_FOUR, measure: ASKED, should_be: 6, going: "behind" }));
  renderAt("/projects");
  const row = await screen.findByRole("button", { name: /^Run 10 km/ });
  await waitFor(() => {
    expect(row).toHaveTextContent(/Goal\. Now 4 km Behind/);
  });
});
