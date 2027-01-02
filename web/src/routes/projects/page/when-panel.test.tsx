import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import type { Place } from "@/routes/projects/places";
import { renderAt } from "@/test/app";
import { fakeSchedule, rule, scheduleAnswers } from "@/test/fake-schedule";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

type CanHappen = Schemas["CanHappen"];

const CONTOSO = { item_id: "p1", name: "Contoso" };
const WORK = { id: "work", name: "Work" };
const DEEP = { id: "deep", name: "Deep work" };
const WEEKDAYS = [0, 1, 2, 3, 4];

/** What Jess answers for a task that follows its project, Contoso, in Work. */
function answer(more: Partial<CanHappen> = {}): CanHappen {
  const windows = { windows: [WORK], said_by: CONTOSO, strength: "always" } as const;
  return {
    ranges: [{ starts_at: "2027-01-11T08:00:00Z", ends_at: "2027-01-11T15:00:00Z" }],
    unmet: null,
    windows: { ...windows, windows: [...windows.windows] },
    days: null,
    above: { windows: { ...windows, windows: [...windows.windows] }, days: null },
    theirs: [],
    usual: [{ days: WEEKDAYS, starts: "09:00:00", ends: "16:00:00" }],
    ...more,
  };
}

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

interface Given {
  found: CanHappen;
  /** What it would be with the hours of the form. */
  tried?: (hours: Schemas["ItemHours"]) => CanHappen;
  rules?: Schemas["RuleView"][];
  place?: Place;
}

async function open({ found, tried, rules = [], place }: Given) {
  const fake = new FakeItems([
    item("p1", { title: "Contoso", preset: "project" }),
    item("t1", { title: "Call the bank", parent_id: "p1", place: place ?? null }),
  ]);
  let now = found;
  serve(
    fake.routes({
      ...scheduleAnswers(fakeSchedule({ rules })),
      "GET /api/settings": () =>
        Response.json({ shortcuts: {}, region_override: "GB", home_time_zone: "Europe/Paris" }),
      "GET /api/items/t1/can-happen": () => Response.json(now),
      "POST /api/items/t1/can-happen": (_, { body }) => {
        const { hours } = body as { hours: Schemas["ItemHours"] };
        now = tried?.(hours) ?? found;
        return Response.json(now);
      },
    }),
  );
  renderAt("/projects/t1");
  const facts = within(await screen.findByRole("region", { name: "Facts" }));
  await facts.findByText("Can happen");
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "When it can happen" }));
  const form = within(await screen.findByRole("form", { name: "When can it happen?" }));
  return { fake, facts, form };
}

const saved = (fake: FakeItems) => fake.sent.filter(({ method }) => method === "PUT");

it("sets a task back to its project's hours", async () => {
  const own = answer({
    windows: { windows: [DEEP], said_by: { item_id: "t1" }, strength: "ask_first" },
    usual: [{ days: [0, 2], starts: "09:00:00", ends: "11:30:00" }],
  });
  const { fake, facts, form } = await open({
    found: own,
    tried: ({ windows }) => (windows.length ? own : answer()),
    rules: [
      rule("own", { kind: "hours", windows: ["deep"] }, { item_id: "t1" }),
      {
        ...rule("cap", { kind: "limit_week", minutes: 120 }, { item_id: "t1" }),
        strength: "always",
      },
    ],
  });
  expect(facts.getByText("Mon, Wed, 09:00 to 11:30")).toBeInTheDocument();
  expect(await form.findByRole("button", { name: "Deep work", pressed: true })).toBeInTheDocument();
  expect(form.getByRole("button", { name: "Work" })).toHaveAttribute("aria-pressed", "false");

  fireEvent.click(form.getByRole("button", { name: "Use the hours of Contoso" }));
  expect(form.getByRole("button", { name: "Work" })).toHaveAttribute("aria-pressed", "true");
  expect(form.getByText("From Contoso. Change it for this task only.")).toBeInTheDocument();
  await waitFor(() => {
    expect(form.getByRole("status")).toHaveTextContent(
      "So it can happen: weekdays, 09:00 to 16:00.",
    );
  });
  fireEvent.click(form.getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Saved. It counts from your next replan")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Undo/ })).toBeInTheDocument();
  // Inherited, not copied; its weekly limit, which the form doesn't show, stays as strict as it was
  const body = { windows: [], days: null, week_minutes: 120, strength: null };
  expect(saved(fake)).toMatchObject([{ path: "/api/items/t1/hours", body }]);
  expect(await facts.findByText("Weekdays, 09:00 to 16:00")).toBeInTheDocument();
});

it("shows a place's hours in its time zone with yours beside, and saves them for the place", async () => {
  const weekly = WEEKDAYS.map((day) => ({ day, starts: "09:00:00", ends: "16:00:00" }));
  const dates = [{ on: "2027-01-01", ranges: [] }];
  const place = {
    place_id: "pl",
    item_id: null,
    mode: null,
    person: null,
    time_zone: "Asia/Tokyo",
  };
  const { fake, form } = await open({
    found: answer({ theirs: [{ ...place, hours: { weekly, dates } }] }),
    place: { id: "pl", source: "typed", name: null, address: "1 Example Street", untrusted: false },
  });
  const open_ = form.getByRole("button", { name: "Mon to Fri, 09:00 to 16:00" });
  expect(form.getByText(/^0[12]:00 to 0[89]:00 your time$/)).toBeInTheDocument();
  expect(
    form.getByText(/^The hours of 1 Example Street: they count for every task there\. In Japan/),
  ).toBeInTheDocument();

  fireEvent.click(open_);
  const fields = within(form.getByRole("group", { name: "Open" }));
  fireEvent.click(fields.getByRole("button", { name: "Friday" }));
  fireEvent.change(fields.getByLabelText("To"), { target: { value: "08:00" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));
  expect(form.getByRole("alert")).toHaveTextContent("an end after their start");
  expect(saved(fake)).toEqual([]);
  fireEvent.change(fields.getByLabelText("To"), { target: { value: "15:00" } });
  fireEvent.click(form.getByRole("button", { name: "Save" }));

  await screen.findByText("Saved. It counts from your next replan");
  const hours = [0, 1, 2, 3].map((day) => ({ day, starts: "09:00", ends: "15:00" }));
  expect(saved(fake)).toMatchObject([
    { body: { theirs: { opening: { time_zone: "Asia/Tokyo", hours: { weekly: hours, dates } } } } },
  ]);
});

it("says a task's own hours are its own until they are changed for its place", async () => {
  const weekly = WEEKDAYS.map((day) => ({ day, starts: "09:00:00", ends: "16:00:00" }));
  const own = {
    place_id: null,
    item_id: "t1",
    mode: null,
    person: null,
    time_zone: "Europe/Paris",
  };
  const { form } = await open({
    found: answer({ theirs: [{ ...own, hours: { weekly, dates: [] } }] }),
    place: { id: "pl", source: "typed", name: null, address: "1 Example Street", untrusted: false },
  });
  expect(form.getByText(/for this task only\. Change them here/)).toBeInTheDocument();

  fireEvent.click(form.getByRole("button", { name: "Mon to Fri, 09:00 to 16:00" }));
  fireEvent.click(form.getByRole("button", { name: "Friday" }));
  expect(form.getByText(/^The hours of 1 Example Street: they count/)).toBeInTheDocument();
});

it.each<[NonNullable<CanHappen["unmet"]>["one"], string]>([
  [["person"], "Never: no time in common"],
  [
    ["windows", "person"],
    "Not possible: your hours in Work and when Marta and Tom can be reached never all meet",
  ],
])("names the people who can't be reached together once, with %s", async (one, why) => {
  const hours = { weekly: [], dates: [] };
  const people = ["Marta", "Tom"].map((name) => ({ id: name, name, time_zone: "UTC", hours }));
  const unmet = { one, other: "person" as const, people };
  const { facts } = await open({ found: answer({ ranges: [], usual: [], unmet }) });
  expect(facts.getByText(why)).toBeInTheDocument();
});

it("says which sides don't meet, and gives the focus back to More when it closes", async () => {
  const { facts, form } = await open({
    found: answer({
      ranges: [],
      usual: [],
      unmet: { one: ["windows"], other: "item", people: [] },
    }),
  });
  const why = "your hours in Work and their opening hours don't meet";
  expect(facts.getByText(`Not possible: ${why}`)).toBeInTheDocument();
  await waitFor(() => {
    expect(form.getByRole("status")).toHaveTextContent(`So it can't happen: ${why}.`);
  });
  expect(document.activeElement).toBe(await form.findByRole("button", { name: "Work" }));
  fireEvent.click(form.getByRole("button", { name: "Leave it" }));
  expect(screen.getByRole("button", { name: "More" })).toHaveFocus();
});
