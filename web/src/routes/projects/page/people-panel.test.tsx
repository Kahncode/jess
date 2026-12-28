// Who a task is with, on its page: the form, and what to do when they have no time in common.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { hoursOf, person } from "@/test/fake-people";
import { type Answer, FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

type Unmet = Schemas["Unmet"];

const MARTA = person("marta", { name: "Marta", hours: hoursOf("Europe/Paris", "09:00", "12:00") });
const PAUL = person("paul", { name: "Paul Berg", hours: hoursOf("Asia/Tokyo", "14:00", "17:00") });
const TOM = person("tom", { name: "Tom" });
const named = ({ id, name }: Schemas["PersonView"]) => ({ id, name });

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** A task with Marta and Paul, whom it needs to reach: their hours meet only when `unmet` says so. */
async function open(unmet: Unmet | null, more: Record<string, Answer> = {}) {
  const fake = new FakeItems([
    item("t1", {
      title: "Check the numbers",
      reach_people: true,
      people: [MARTA, PAUL].map(named),
    }),
  ]);
  const people = [MARTA, PAUL, TOM];
  for (const { id, name } of people) fake.names[id] = name;
  const windows = { windows: [], said_by: null, strength: null };
  serve(
    fake.routes({
      "GET /api/settings": () =>
        Response.json({ shortcuts: {}, region_override: "GB", home_time_zone: "Europe/Paris" }),
      "GET /api/people": () => Response.json(people),
      "POST /api/people": (_, { body }) => {
        const made = person("new", body as { name: string });
        people.push(made);
        fake.names[made.id] = made.name;
        return Response.json({ change_set_id: "c1", summary: "Added", value: made });
      },
      "GET /api/items/t1/can-happen": () => {
        const reach = fake.items.get("t1")?.reach_people;
        const usual = [{ days: [1], starts: "09:00:00", ends: "12:00:00" }];
        const above = { windows, days: null };
        const found = { ranges: [], windows, days: null, above, theirs: [], usual };
        return Response.json({ ...found, unmet: reach ? unmet : null });
      },
      ...more,
    }),
  );
  renderAt("/projects/t1");
  const facts = within(await screen.findByRole("region", { name: "Facts" }));
  await facts.findByText("Can happen");
  return { fake, facts };
}

async function openForm() {
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Who it is with" }));
  return within(await screen.findByRole("form", { name: "Who is it with?" }));
}

const press = (form: Awaited<ReturnType<typeof openForm>>, name: string) => {
  fireEvent.click(form.getByRole("button", { name }));
};
const saved = (fake: FakeItems) => fake.sent.filter(({ path }) => path.startsWith("/api/items"));

/** Undo on the line, then what the live stream says changed. */
async function undo(tables: string[]) {
  fireEvent.click(await screen.findByRole("button", { name: /^Undo/ }));
  await screen.findByText("Undone");
  act(() => {
    FakeEventSource.latest().emit("changed", { tables });
  });
}

it("changes who a task is with, and takes it back with Undo", async () => {
  const { fake, facts } = await open(null);
  expect(facts.getByText("Marta and Paul Berg")).toBeInTheDocument();
  const form = await openForm();
  // The time zone only of the one whose clock differs
  expect(form.getByText("Mon to Fri, 09:00 to 12:00")).toBeInTheDocument();
  expect(form.getByText("Mon to Fri, 14:00 to 17:00, Tokyo time")).toBeInTheDocument();

  press(form, "Remove Paul Berg");
  const field = form.getByRole("textbox", { name: "Add a person" });
  expect(field).toHaveFocus();
  fireEvent.change(field, { target: { value: "to" } });
  fireEvent.keyDown(field, { key: "Enter" });
  expect(form.getByText("Any time")).toBeInTheDocument();
  expect(saved(fake)).toEqual([]);
  fireEvent.click(form.getByRole("switch", { name: "Plan it when they can be reached" }));
  press(form, "Save");

  await screen.findByText("With Marta and Tom. It counts from your next replan");
  expect(saved(fake)).toEqual([
    {
      method: "PUT",
      path: "/api/items/t1/people",
      body: { person_ids: ["marta", "tom"], reach_people: false },
    },
  ]);
  await facts.findByText("Marta and Tom");
  await undo(["change_sets", "items"]);
  await facts.findByText("Marta and Paul Berg");
});

it("adds someone Jess doesn't know yet", async () => {
  const { fake, facts } = await open(null);
  const form = await openForm();
  fireEvent.change(form.getByRole("textbox", { name: "Add a person" }), {
    target: { value: " Lena " },
  });
  press(form, "Add Lena, someone new");
  await form.findByRole("button", { name: "Remove Lena" });
  press(form, "Save");
  await facts.findByText("Marta, Paul Berg and Lena");
  expect(saved(fake)[0]?.body).toMatchObject({ person_ids: ["marta", "paul", "new"] });
});

it("says they have no time in common, and plans it anyway until Undo", async () => {
  const reached = [MARTA, PAUL].map(({ id, name, hours }) => {
    if (!hours) throw new Error("They have hours");
    return { id, name, ...hours };
  });
  const { fake, facts } = await open({ one: ["person"], other: "person", people: reached });
  const title = "Marta and Paul Berg have no time in common";
  const card = await screen.findByRole("region", { name: title });
  const change = () => screen.getByRole("button", { name: "Change who it's with" });
  expect(card).toHaveTextContent("Mon to Fri, 14:00 to 17:00, Tokyo time");
  expect(facts.getByText("Never: no time in common")).toBeInTheDocument();

  // The form takes its place, and gives the focus back to it
  fireEvent.click(change());
  const form = within(await screen.findByRole("form", { name: "Who is it with?" }));
  expect(screen.queryByRole("region", { name: title })).toBeNull();
  press(form, "Leave it");
  expect(change()).toHaveFocus();

  fireEvent.click(screen.getByRole("button", { name: "Plan it anyway" }));
  await waitFor(() => {
    expect(screen.queryByRole("region", { name: title })).toBeNull();
  });
  expect(saved(fake)).toEqual([
    { method: "PATCH", path: "/api/items/t1", body: { reach_people: false } },
  ]);
  await undo(["change_sets", "items"]);
  await screen.findByRole("region", { name: title });
});
