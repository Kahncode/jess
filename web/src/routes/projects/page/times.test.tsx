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
    series: series("t1", { times: ["10:00:00"], if_missed: "skip" }),
    occurrences: [
      occurrence("o1", "2026-12-20", at),
      occurrence("o2", "2026-12-27", at),
      occurrence("o0", "2026-12-13", { ...at, status: "done", done_at: "2026-12-13T10:00:00Z" }),
    ],
  });
  return fake;
}

describe("the times and reminders of the item page", () => {
  it("lists several times of one day under it, and skips one of them alone", async () => {
    const fake = new FakeItems([item("t1", { title: "Take the pills" })]);
    const at = (time: string) => ({ due_time: time });
    fake.times.repeats.set("t1", {
      series: series("t1", { rule: "FREQ=DAILY", times: ["08:00:00", "20:00:00"] }),
      occurrences: [
        occurrence("o1", "2026-12-18", at("08:00:00")),
        occurrence("o2", "2026-12-18", at("20:00:00")),
        occurrence("o3", "2026-12-19", at("08:00:00")),
      ],
    });
    serve(fake.routes(GB));
    renderAt("/projects/t1");
    const day = within(await times()).getByRole("group", { name: "Fri 18/12" });
    expect(day).toHaveTextContent(/^Fri 18\/1208:00Next.*20:00/);
    fireEvent.click(within(day).getByRole("button", { name: "Skip this one: Fri 18/12, 08:00" }));
    expect(await line()).toHaveTextContent("Skipped Fri 18/12, 08:00. Next: Fri 18/12, 20:00");
    expect(fake.times.repeatOf("t1").occurrences.map((o) => o.status)).toEqual([
      "skipped",
      "open",
      "open",
    ]);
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
      expect(await times()).toHaveTextContent("Sat 19/12, 10:00Next. Moved from Sun 20/12, 10:00");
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
    expect(await line()).toHaveTextContent("Skipped Sun 20/12, 10:00. Next: Sun 27/12, 10:00");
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
