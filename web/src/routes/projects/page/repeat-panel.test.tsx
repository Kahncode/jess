import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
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

describe("the Repeat form", () => {
  it("makes a task repeat on a schedule, saying back the next dates", async () => {
    const fake = new FakeItems([item("t1", { title: "Car inspection" })]);
    const next = (url: URL) =>
      Response.json(
        url.searchParams.get("rule") === "FREQ=YEARLY;INTERVAL=2" &&
          url.searchParams.get("starts_on") === "2024-12-14"
          ? [
              { on: "2028-12-14", at: null },
              { on: "2030-12-14", at: null },
            ]
          : [{ on: "2026-12-17", at: null }],
      );
    serve(fake.routes({ ...GB, "GET /api/items/t1/repeat/times": next }));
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
      repeat: { rule: "FREQ=YEARLY;BYMONTH=3,9;BYDAY=1MO;COUNT=4", times: [] },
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

  it("repeats at several times a day, one by one, saying what a missed day leaves", async () => {
    const fake = new FakeItems([item("t1", { title: "Take the pills" })]);
    const next = (url: URL) =>
      Response.json(url.searchParams.getAll("times").map((at) => ({ on: "2026-12-18", at })));
    serve(fake.routes({ ...GB, "GET /api/items/t1/repeat/times": next }));
    renderAt("/projects/t1");
    const form = await repeatForm();
    fireEvent.change(form.getByRole("combobox", { name: "Unit" }), { target: { value: "days" } });
    fireEvent.click(form.getByRole("button", { name: "Set a time" }));
    fireEvent.change(form.getByLabelText("At"), { target: { value: "08:00" } });
    fireEvent.click(form.getByRole("button", { name: "Add a time" }));
    fireEvent.change(form.getByLabelText("And at"), { target: { value: "20:00" } });
    expect(form.getByText(/after a missed day, there are 2 to do/)).toBeInTheDocument();
    expect(
      await form.findByText(/Next: Fri 18\/12, 08:00, then Fri 18\/12, 20:00\./),
    ).toBeInTheDocument();
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent("RepeatsEvery day at 08:00 and 20:00");
    });
  });

  it("repeats every few hours between two times, which opens as it was set", async () => {
    const fake = new FakeItems([item("t1", { title: "Water the seedlings" })]);
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    let form = await repeatForm();
    fireEvent.click(form.getByRole("button", { name: "Set a time" }));
    fireEvent.click(form.getByRole("button", { name: "Every few hours" }));
    expect(form.getByText("At 09:00, 12:00, 15:00 and 18:00.")).toBeInTheDocument();
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent(
        "RepeatsEvery Thursday, every 3 hours from 09:00 to 18:00",
      );
    });
    expect(fake.sent.at(-1)?.body).toMatchObject({
      repeat: { times: ["09:00:00", "12:00:00", "15:00:00", "18:00:00"] },
    });

    form = await repeatForm();
    expect(form.getByRole("spinbutton", { name: "Hours apart" })).toHaveValue(3);
    fireEvent.click(form.getByRole("button", { name: "Choose each time" }));
    expect(form.getAllByLabelText("And at")).toHaveLength(3);
    fireEvent.click(form.getByRole("button", { name: "Remove 12:00" }));
    fireEvent.click(form.getByRole("button", { name: "Repeat" }));
    await waitFor(async () => {
      expect(await facts()).toHaveTextContent("RepeatsEvery Thursday at 09:00, 15:00 and 18:00");
    });
  });
});
