import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { type FakeSchedule, fakeSchedule, rule, scheduleAnswers } from "@/test/fake-schedule";
import { fakeSettings, secret } from "@/test/fake-settings";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

const PAGE = "/settings/schedule-rules";
const CONTOSO = { item_id: "p1", name: "Contoso" };

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function open(jess: FakeSchedule, secrets: ReturnType<typeof secret>[] = []) {
  fakeSettings({ secrets, settings: { shortcuts: {}, region_override: "GB" } }, undefined, {
    ...scheduleAnswers(jess),
    "GET /api/items": () => Response.json({ items: [], next_offset: null }),
  });
  return renderAt(PAGE);
}

const row = async (name: string) => within(await screen.findByRole("group", { name }));

it("changes a project's rule, which then shows on the project's page", async () => {
  const jess = fakeSchedule();
  jess.rules.push(rule("days", { kind: "hours", windows: ["work"], days: [1, 2, 3] }, CONTOSO));
  const items = new FakeItems([item("p1", { title: "Contoso", preset: "project" })]);
  const windows = { windows: [{ id: "work", name: "Work" }], said_by: CONTOSO, strength: "always" };
  const canHappen = () => {
    const days = { days: [2, 3], said_by: CONTOSO, strength: "always" };
    return Response.json({ ranges: [], unmet: null, windows, days, theirs: [], usual: [] });
  };
  serve(items.routes({ ...scheduleAnswers(jess), "GET /api/items/p1/can-happen": canHappen }));
  const { router } = renderAt(PAGE);

  const contoso = await row("Contoso, only in");
  fireEvent.click(contoso.getByRole("button", { name: "Always" }));
  fireEvent.click(contoso.getByRole("button", { name: "Change it: Work, Tue to Thu" }));
  fireEvent.click(contoso.getByRole("button", { name: "Tuesday" }));
  fireEvent.click(contoso.getByRole("button", { name: "Save" }));
  await contoso.findByRole("button", { name: "Change it: Work, Wed, Thu" });
  await waitFor(() => {
    expect(jess.writes).toEqual([
      ["PATCH /api/rules/days", { strength: "always" }],
      ["PATCH /api/rules/days", { parameters: { kind: "hours", windows: ["work"], days: [2, 3] } }],
    ]);
  });

  fireEvent.click(contoso.getByRole("link", { name: "Contoso" }));
  const facts = within(await screen.findByRole("region", { name: "Facts" }));
  expect(router.state.location.pathname).toBe("/projects/p1");
  expect(await facts.findByText("Wed, Thu, in Work")).toBeInTheDocument();
});

it("changes how full a day gets, apart from the other limits, and removes a rule", async () => {
  const jess = fakeSchedule();
  const evening = { starts: "18:00:00", ends: "00:00:00" };
  jess.rules.unshift(rule("evening", { kind: "limit_day", tasks: 1, ...evening }));
  open(jess);

  const day = await row("Planned in a day, at most");
  fireEvent.click(day.getByRole("button", { name: "Change it: 6 h" }));
  expect(day.queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  fireEvent.change(day.getByLabelText("Hours"), { target: { value: "25" } });
  fireEvent.click(day.getByRole("button", { name: "Save" }));
  expect(day.getByRole("alert")).toBeInTheDocument();
  fireEvent.change(day.getByLabelText("Hours"), { target: { value: "4" } });
  fireEvent.change(day.getByLabelText("Minutes"), { target: { value: "30" } });
  fireEvent.click(day.getByRole("button", { name: "Save" }));
  expect(await day.findByRole("button", { name: "Change it: 4 h 30" })).toBeInTheDocument();

  const evenings = await row("18:00 to 00:00, at most");
  fireEvent.click(evenings.getByRole("button", { name: "Change it: 1 task" }));
  fireEvent.click(evenings.getByRole("button", { name: "Remove" }));
  await waitFor(() => {
    expect(jess.rules.map(({ id }) => id)).toEqual(["day", "pause", "break"]);
  });
  expect(jess.rules[0]?.parameters).toMatchObject({ kind: "limit_day", minutes: 270 });
});

it("adds a rule for a kind of work, and says when there is one already", async () => {
  const jess = fakeSchedule();
  open(jess);
  fireEvent.click(await screen.findByRole("button", { name: "Preferred time" }));
  const form = within(screen.getByRole("form", { name: "Preferred time" }));
  fireEvent.change(form.getByLabelText("For"), { target: { value: "mode:call" } });
  jess.refusal = "rule_exists";
  fireEvent.click(form.getByRole("button", { name: "Add it" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("a rule of this kind");
  fireEvent.click(form.getByRole("button", { name: "Add it" }));

  await row("Calls, rather");
  expect(jess.rules.at(-1)).toMatchObject({
    parameters: { kind: "preferred", starts: "12:00", ends: "14:00", days: null },
    applies_to: { mode: "call" },
    strength: "when_possible",
  });
});

it("changes how you get around, and asks for a Maps key only while there is none", async () => {
  const jess = fakeSchedule();
  const { router, unmount } = open(jess);
  fireEvent.change(await screen.findByRole("combobox", { name: "In your city" }), {
    target: { value: "walking" },
  });
  await waitFor(() => {
    expect(jess.writes).toEqual([["PATCH /api/travel-rules", { city_mode: "walking" }]]);
  });
  expect(await screen.findByText(/I need a Google Maps key/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Set it up" }));
  await waitFor(() => {
    expect(router.state.location.search).toEqual({ open: "maps-key" });
  });
  unmount();

  open(jess, [{ ...secret("m", "Google Maps key"), kind: "maps_key" }]);
  expect(await screen.findByRole("combobox", { name: "In your city" })).toHaveValue("walking");
  await waitFor(() => {
    expect(screen.queryByText(/I need a Google Maps key/)).not.toBeInTheDocument();
  });
});

it("turns a rule in your own words off and removes it, and never opens a form for it", async () => {
  const said = "No calls on Friday afternoons";
  const script = { script: "friday_calls", version: "a".repeat(40) };
  const jess = fakeSchedule();
  jess.rules.push(rule("own", { kind: "own_words", words: said, ...script }, { mode: "call" }));
  open(jess);

  const own = await row(said);
  expect(own.getByText("Calls")).toBeInTheDocument();
  expect(own.queryByRole("button", { name: /^Change it/ })).not.toBeInTheDocument();
  fireEvent.click(own.getByRole("switch", { name: "Follow this rule" }));
  expect(await own.findByText("Calls, Off")).toBeInTheDocument();
  fireEvent.click(own.getByRole("button", { name: "Remove" }));
  await waitFor(() => {
    expect(jess.writes.map(([address]) => address)).toEqual([
      "PATCH /api/rules/own",
      "DELETE /api/rules/own",
    ]);
  });
  expect(jess.writes[0]?.[1]).toEqual({ is_on: false });
});

it("says your usual day beside the limit, once it knows one", async () => {
  const learned = (days: number) => ({
    usual_day: { days, minutes: 280, planned_minutes: 280, weekdays: [], modes: [], windows: [] },
    lengths: [],
  });
  const answers = (days: number) => ({
    ...scheduleAnswers(fakeSchedule()),
    "GET /api/items": () => Response.json({ items: [], next_offset: null }),
    "GET /api/plan/learned": () => Response.json(learned(days)),
  });
  const settings = { shortcuts: {}, region_override: "GB" };
  fakeSettings({ settings }, undefined, answers(12));
  const { unmount } = renderAt(PAGE);
  expect(
    await screen.findByText(/^You usually finish 4 h 40 a day, so I plan up to that\. Urgent/),
  ).toBeVisible();
  unmount();

  // Nothing learned yet: the limit alone
  fakeSettings({ settings }, undefined, answers(0));
  renderAt(PAGE);
  expect(await screen.findByText(/^Where I start\./)).toBeVisible();
});
