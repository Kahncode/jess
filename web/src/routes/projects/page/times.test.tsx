import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { occurrence, series } from "@/test/fake-times";
import { FakeItems, item } from "@/test/items";

// Thursday 17/12/26, noon where the tests run
const NOW = new Date("2026-12-17T12:00:00");
const GB = { "GET /api/settings": () => Response.json({ shortcuts: {}, region_override: "GB" }) };

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const more = async (choice: string) => {
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("menuitem", { name: choice }));
};
const line = () => screen.findByRole("status");
const times = () => screen.findByRole("region", { name: "Times" });

/** Water the plants, every Sunday at 10:00: two times to come, one done. */
function plants() {
  const fake = new FakeItems([item("t1", { title: "Water the plants" })]);
  const at = { due_time: "10:00:00" };
  fake.times.repeats.set("t1", {
    series: series("t1", { at: "10:00:00", if_missed: "skip" }),
    occurrences: [
      occurrence("o1", "2026-12-20", at),
      occurrence("o2", "2026-12-27", at),
      occurrence("o0", "2026-12-13", { ...at, status: "done", done_at: "2026-12-13T10:00:00Z" }),
    ],
  });
  return fake;
}

describe("Repeat and remind on the item page", () => {
  it("makes a task repeat on a schedule, saying back the next dates", async () => {
    const fake = new FakeItems([item("t1", { title: "Car inspection" })]);
    const next = (url: URL) =>
      Response.json(
        url.searchParams.get("rule") === "FREQ=YEARLY;INTERVAL=2" &&
          url.searchParams.get("starts_on") === "2024-12-14"
          ? ["2028-12-14", "2030-12-14"]
          : ["2026-12-17"],
      );
    serve(fake.routes({ ...GB, "GET /api/items/t1/repeat/dates": next }));
    renderAt("/projects/t1");
    await more("Repeat");
    const form = await screen.findByRole("form", { name: "Repeat" });
    fireEvent.change(within(form).getByRole("spinbutton", { name: "Every" }), {
      target: { value: "2" },
    });
    fireEvent.change(within(form).getByRole("combobox", { name: "Unit" }), {
      target: { value: "years" },
    });
    fireEvent.change(within(form).getByLabelText("From"), { target: { value: "2024-12-14" } });
    await waitFor(() => {
      expect(form).toHaveTextContent("Next: 14/12/28, then 14/12/30.");
    });
    fireEvent.click(within(form).getByRole("button", { name: "Repeat" }));

    expect(await line()).toHaveTextContent(
      "Every 2 years, from 14/12/24. If it's missed, it stays until done.",
    );
    expect(fake.sent.at(-1)).toMatchObject({
      method: "PUT",
      path: "/api/items/t1/repeat",
      body: {
        repeat: {
          kind: "schedule",
          rule: "FREQ=YEARLY;INTERVAL=2",
          starts_on: "2024-12-14",
          if_missed: "still_needed",
          zone_mode: "follows_me",
        },
      },
    });
    const facts = await screen.findByRole("region", { name: "Facts" });
    expect(facts).toHaveTextContent("RepeatsEvery 2 years, from 14/12/24");
    expect(facts).toHaveTextContent("If missedStill needed");
  });

  /** The Repeat form, opened. */
  const repeatForm = async () => {
    await more("Repeat");
    return within(await screen.findByRole("form", { name: "Repeat" }));
  };
  const facts = () => screen.findByRole("region", { name: "Facts" });

  it("repeats every weekday at a time, which opens as it was set and can be cleared", async () => {
    const fake = new FakeItems([item("t1", { title: "Close the shop" })]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    let form = await repeatForm();
    fireEvent.click(form.getByRole("button", { name: "Monday to Friday" }));
    fireEvent.click(form.getByRole("button", { name: "Set a time" }));
    fireEvent.change(form.getByLabelText("At"), { target: { value: "18:00" } });
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent("RepeatsEvery weekday at 18:00");
    });

    form = await repeatForm();
    expect(form.getByRole("button", { name: "Friday" })).toHaveAttribute("aria-pressed", "true");
    expect(form.getByRole("button", { name: "Saturday" })).toHaveAttribute("aria-pressed", "false");
    expect(form.getByLabelText("At")).toHaveValue("18:00");
    fireEvent.click(form.getByRole("button", { name: "No set time" }));
    fireEvent.click(form.getByRole("button", { name: "Friday" }));
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent(
        /RepeatsEvery Monday, Tuesday, Wednesday and Thursday(?! at)/,
      );
    });
  });

  it("repeats on a weekday of chosen months, a number of times", async () => {
    const fake = new FakeItems([item("t1", { title: "Test the alarm" })]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    const form = await repeatForm();
    fireEvent.change(form.getByRole("combobox", { name: "Unit" }), { target: { value: "years" } });
    fireEvent.click(form.getByRole("button", { name: "Choose the months and days" }));
    // From December, the month it starts in
    for (const month of ["December", "March", "September"])
      fireEvent.click(form.getByRole("button", { name: month }));
    fireEvent.click(form.getByRole("button", { name: "A day of the week" }));
    fireEvent.change(form.getByRole("combobox", { name: "Which one" }), { target: { value: "1" } });
    fireEvent.change(form.getByRole("combobox", { name: "Day of the week" }), {
      target: { value: "0" },
    });
    fireEvent.click(form.getByRole("button", { name: "Set when it ends" }));
    fireEvent.change(form.getByRole("spinbutton", { name: "Times" }), { target: { value: "4" } });
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent(
        "RepeatsThe first Monday of March and September, 4 times",
      );
    });
    expect(fake.sent.at(-1)?.body).toMatchObject({
      repeat: { rule: "FREQ=YEARLY;BYMONTH=3,9;BYDAY=1MO;COUNT=4", at: null },
    });
  });

  it.each([
    { presses: ["A day of the week"], rule: "FREQ=MONTHLY;BYDAY=1MO" },
    { presses: ["A day of the week", "Days of the month"], rule: "FREQ=MONTHLY;BYMONTHDAY=1" },
  ])("sends $rule when the kind of day changed while From was empty", async (chosen) => {
    const fake = new FakeItems([item("t1", { title: "Pay the rent" })]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    const form = await repeatForm();
    fireEvent.change(form.getByRole("combobox", { name: "Unit" }), { target: { value: "months" } });
    fireEvent.click(form.getByRole("button", { name: "Choose the days" }));
    fireEvent.change(form.getByLabelText("From"), { target: { value: "" } });
    for (const name of chosen.presses) fireEvent.click(form.getByRole("button", { name }));
    fireEvent.change(form.getByLabelText("From"), { target: { value: "2026-12-17" } });
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(() => {
      expect(fake.sent.at(-1)?.body).toMatchObject({ repeat: { rule: chosen.rule } });
    });
  });

  it("has a time of day after it was last done too", async () => {
    const fake = new FakeItems([item("t1", { title: "Change the filter" })]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    const form = await repeatForm();
    fireEvent.click(form.getByRole("button", { name: "After I last did it" }));
    fireEvent.click(form.getByRole("button", { name: "Set a time" }));
    fireEvent.change(form.getByLabelText("At"), { target: { value: "08:30" } });
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent("RepeatsA week after you last did it, at 08:30");
    });
  });

  it("moves one time, leaving the others, and Undo puts it back", async () => {
    const fake = plants();
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    fireEvent.click(
      within(await times()).getByRole("button", { name: "Move this one: Sun 20/12, 10:00" }),
    );
    const form = await screen.findByRole("form", { name: "Move this one" });
    expect(form).toHaveTextContent("Sun 20/12, 10:00. The others stay on Sundays.");
    fireEvent.change(within(form).getByLabelText("Day"), { target: { value: "2026-12-19" } });
    fireEvent.click(within(form).getByRole("button", { name: "Move it" }));

    expect(await line()).toHaveTextContent("This one moved to Sat 19/12 10:00. The others stay");
    await waitFor(async () => {
      expect(await times()).toHaveTextContent("Sat 19/12, 10:00Next. Moved from Sun 20/12");
    });
    expect(await times()).toHaveTextContent("Sun 27/12, 10:00");

    fireEvent.click(within(await line()).getByRole("button", { name: /Undo/ }));
    // The undo comes back on the live stream, as from any other tab
    await waitFor(() => {
      expect(fake.times.repeatOf("t1").occurrences[0]?.due_on).toBe("2026-12-20");
    });
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["change_sets", "occurrences"] });
    });
    await waitFor(async () => {
      expect(await times()).toHaveTextContent("Sun 20/12, 10:00NextMove this one");
    });
  });

  it("skips one time, saying which comes next", async () => {
    const fake = plants();
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    fireEvent.click(
      within(await times()).getByRole("button", { name: "Skip this one: Sun 20/12, 10:00" }),
    );
    expect(await line()).toHaveTextContent("Skipped Sun 20/12. Next: Sun 27/12");
    await waitFor(async () => {
      expect(await times()).toHaveTextContent("Sun 20/12, 10:00Skipped");
    });
  });

  it("reminds you when another task is done, or at the latest on a day, and shows it", async () => {
    const fake = new FakeItems([
      item("p1", { title: "Workshop", preset: "project" }),
      item("t1", { title: "Invite the last guests", parent_id: "p1" }),
      item("t2", { title: "Book the room", parent_id: "p1" }),
    ]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    await more("Remind me");
    const form = await screen.findByRole("form", { name: "Remind me" });
    fireEvent.click(within(form).getByRole("button", { name: "When something happens" }));
    expect(within(form).getByRole("combobox", { name: "When" })).toHaveDisplayValue(
      "Book the room is done",
    );
    fireEvent.change(within(form).getByLabelText("Or at the latest"), {
      target: { value: "2026-12-18" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Remind me" }));

    expect(await line()).toHaveTextContent("I'll remind you, as the fake says.");
    const sent = fake.sent.at(-1)?.body as { when: { deadline: string } };
    expect(sent.when).toMatchObject({
      kind: "condition",
      condition: { kind: "items.status", item_id: "t2", status: "done" },
    });
    expect(new Date(sent.when.deadline)).toEqual(new Date("2026-12-18T09:00:00"));
    expect(await screen.findByRole("region", { name: "Jess on this task" })).toHaveTextContent(
      "Remind you, as the fake says",
    );
  });

  it("ticking a repeating task in the list finishes its current time, and the next takes its place", async () => {
    const fake = new FakeItems([item("t1", { title: "Car inspection" })]);
    fake.times.repeats.set("t1", {
      series: series("t1", { rule: "FREQ=YEARLY;INTERVAL=2", starts_on: "2024-12-14" }),
      occurrences: [occurrence("late", "2026-12-14"), occurrence("next", "2028-12-14")],
    });
    serve(fake.routes(GB));
    renderAt("/projects?open=t1");
    expect(await screen.findByText("Late since Mon 14/12. Still needed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Done: Car inspection" }));

    expect(await line()).toHaveTextContent("Done for Mon 14/12");
    expect(await screen.findByText("14/12/28", { selector: ".p-row span" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done: Car inspection" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(fake.times.repeatOf("t1").occurrences[0]?.status).toBe("done");
  });
});
