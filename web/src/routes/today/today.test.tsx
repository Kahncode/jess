import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { dayTask, dayView } from "@/test/day";
import { fakeJess, setOnline } from "@/test/fake-jess";
import { FakeEventSource, held, type Sent } from "@/test/fakes";
import { DENTIST, inboxTests, LISBON, QUOTE, RENT, tap } from "@/test/inbox";
import { calendar, event } from "@/test/week";

inboxTests();
beforeEach(() => {
  // Noon where the test runs, in any time zone: the day's words follow the local hour
  vi.setSystemTime(new Date(2026, 11, 17, 12));
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
});

type Tasks = Schemas["DayTask"][];
const at = (hour: number) => new Date(2026, 11, 17, hour).toISOString();
const OUTLINE = dayTask("Outline", at(9), at(10));
const BANK = dayTask("Call the bank", at(14), at(15));

/** Jess with these cards and today's tasks: finishing one, undoing that and adding one change them. */
function jess(tasks: Tasks, cards = [DENTIST], more: Partial<Schemas["DayView"]> = {}) {
  const days: Record<string, Tasks> = { "2026-12-17": tasks };
  const today = () => days["2026-12-17"] ?? [];
  const sent: [string, unknown][] = [];
  // The answers to finishing these items wait for these
  const slow: Record<string, Promise<void>> = {};
  // How many are on their way, and how often today was read meanwhile
  const finishing = { now: 0, reads: 0 };
  let reach: () => void = () => undefined;
  const mark = (itemId: string, done: boolean) => {
    days["2026-12-17"] = today().map((task) =>
      task.item_id === itemId
        ? { ...task, done, finished_by: done ? `finished-${itemId}` : null }
        : task,
    );
  };
  const written = (id: string, summary: string) =>
    Response.json({ change_set_id: id, summary, value: {} });
  const fake = fakeJess(cards, {
    "GET /api/spaces": () => Response.json([{ id: "work", name: "Work" }]),
    "GET /api/days/*": (url) => {
      reach();
      for (const { item_id, finished_by } of today())
        if (finished_by && fake.state.undone.includes(finished_by)) mark(item_id, false);
      const day = url.pathname.split("/")[3] ?? "";
      if (finishing.now && day === "2026-12-17") finishing.reads += 1;
      return Response.json(dayView({ ...more, day, tasks: days[day] ?? [] }));
    },
    "POST /api/items/*/complete": async (url) => {
      // Decoded, as a server reads it: an id here has its title's spaces
      const id = decodeURIComponent(url.pathname.split("/")[3] ?? "");
      sent.push([url.pathname, null]);
      finishing.now += 1;
      await slow[id];
      finishing.now -= 1;
      mark(id, true);
      return written(`finished-${id}`, "Done");
    },
    "POST /api/days/*/tasks": (url, { body }: Sent) => {
      sent.push([url.pathname, body]);
      const { title } = body as { title: string };
      days["2026-12-17"] = [...today(), dayTask(title)];
      return written("added", `Added "${title}"`);
    },
  });
  reach = () => {
    if (fake.state.offline) throw new TypeError("Failed to fetch");
  };
  return { ...fake, sent, days, slow, finishing };
}

const title = (name: string) => screen.findByRole("heading", { level: 1, name });
const checks = () =>
  screen
    .getAllByRole("button", { name: /^Done: / })
    .map((check) => [check.getAttribute("aria-label"), check.getAttribute("aria-pressed")]);

it("answers what is needed today in place, as the Inbox does, and each follows the other", async () => {
  const { state } = jess([OUTLINE], [DENTIST, LISBON, QUOTE, RENT]);
  state.today = ["dentist", "lisbon", "quote"];
  const { router } = renderAt("/today");
  await title("Three answers today");
  // An approval is given where all it does is shown
  expect(screen.getByRole("link", { name: /Send this email/ })).toHaveAttribute(
    "href",
    "/inbox?open=quote",
  );
  expect(screen.queryByRole("button", { name: /Send it/ })).toBeNull();
  const later = screen.getByRole("region", { name: "Can wait" });
  expect(within(later).getAllByRole("link")).toHaveLength(1);

  tap(/^Thursday/);
  await title("Two answers today");
  expect(state.posted.map(({ id, body }) => [id, body.answer])).toEqual([
    ["dentist", { template: "choose", option: "thu" }],
  ]);
  await waitFor(() => {
    expect(screen.queryByRole("group", { name: "Which time for the dentist?" })).toBeNull();
  });
  expect(screen.getByRole("group", { name: "Which time zone in Lisbon?" })).toHaveFocus();
  tap("Undo");
  await title("Three answers today");
  expect(await screen.findByRole("button", { name: /^Thursday/ })).toBeEnabled();

  // Answered in the Inbox, it is gone here too
  await act(() => router.navigate({ to: "/inbox", search: { open: "lisbon" } }));
  fireEvent.click(await screen.findByRole("button", { name: /Keep home time/ }));
  await waitFor(() => {
    expect(state.posted.map(({ id }) => id)).toEqual(["dentist", "lisbon"]);
  });
  await act(() => router.navigate({ to: "/today" }));
  await title("Two answers today");
  expect(screen.queryByText("Which time zone in Lisbon?")).toBeNull();
});

it("ticks, unticks and adds, and says when the day is finished", async () => {
  const { sent, state } = jess([OUTLINE, BANK], []);
  renderAt("/today");
  await title("Your day is planned");

  tap("Done: Outline");
  expect(await screen.findByText("1 of 2 done")).toBeInTheDocument();
  await waitFor(() => {
    expect(sent).toEqual([["/api/items/item-Outline/complete", null]]);
  });
  await screen.findByText("Done", { selector: ".undo-line *" });
  tap("Done: Call the bank");
  const heading = await screen.findByRole("heading", { name: "That's everything. Good job." });
  expect(heading).toBeInTheDocument();
  await title("Thursday 17/12/26");
  expect(screen.getByText("Your evening is free.")).toBeInTheDocument();
  await waitFor(() => {
    expect(sent).toHaveLength(2);
  });

  await waitFor(() => {
    // Not taken while a tick is on its way; once undone, another would finish it again
    if (!state.undone.length) tap("Done: Outline");
    expect(state.undone).toEqual(["finished-item-Outline"]);
  });

  fireEvent.change(screen.getByRole("textbox", { name: "Add to today" }), {
    target: { value: "Water the plants" },
  });
  tap("Add");
  await screen.findByRole("button", { name: "Done: Water the plants" });
  expect(sent.at(-1)).toEqual([
    "/api/days/2026-12-17/tasks",
    { title: "Water the plants", body: "", preset: "task", space_id: "work" },
  ]);
});

it("keeps a tick on its way when the one before it is done", async () => {
  const { sent, slow, finishing } = jess([OUTLINE, BANK], []);
  const outline = held();
  const bank = held();
  slow["item-Outline"] = outline.until;
  slow["item-Call the bank"] = bank.until;
  renderAt("/today");
  await title("Your day is planned");
  tap("Done: Outline");
  await screen.findByText("1 of 2 done");
  tap("Done: Call the bank");
  await screen.findByText("2 of 2 done");
  await waitFor(() => {
    expect(sent).toHaveLength(2);
  });

  outline.release();
  await screen.findByText("Done", { selector: ".undo-line *" });
  bank.release();
  // Read again once both are done: only then can both be undone
  await waitFor(() => {
    tap("Done: Call the bank");
    expect(screen.getByText("1 of 2 done")).toBeInTheDocument();
  });
  // A day read while a tick is on its way would show it unticked
  expect(finishing.reads).toBe(0);
});

it("becomes the next day at midnight, without reloading", async () => {
  vi.setSystemTime(new Date(2026, 11, 17, 23, 59));
  const { days } = jess([BANK], []);
  days["2026-12-18"] = [];
  renderAt("/today");
  await title("Your day is planned");

  vi.setSystemTime(new Date(2026, 11, 18, 0, 0));
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await title("Nothing planned today");
  expect(screen.getByText("Friday 18/12/26")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open the Week" })).toHaveAttribute("href", "/week");
});

it("shows the last day seen when offline, to read only, and never as today's", async () => {
  const { state } = jess([OUTLINE], [DENTIST]);
  state.today = ["dentist"];
  const first = renderAt("/today");
  await title("One answer today");
  await screen.findByRole("button", { name: "Done: Outline" });
  first.unmount();

  // The next morning, with no connection
  state.offline = true;
  setOnline(false);
  vi.setSystemTime(new Date(2026, 11, 18, 8));
  renderAt("/today");
  expect(await screen.findByText(/This is from yesterday 1\d:00/)).toBeInTheDocument();
  await title("Friday 18/12/26");
  expect(screen.getByRole("heading", { level: 2, name: "Thursday 17/12" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Done: Outline" })).toBeDisabled();
  expect(screen.queryByRole("textbox", { name: "Add to today" })).toBeNull();
  // Its answers wait, as in the Inbox
  tap(/^Thursday/);
  expect(await screen.findByText("Saved here: Thursday. Not sent yet.")).toBeInTheDocument();

  state.offline = false;
  act(() => {
    setOnline(true);
  });
  await waitFor(() => {
    expect(state.posted.map(({ id }) => id)).toEqual(["dentist"]);
  });
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
  });
  await title("Nothing planned today");
  expect(screen.queryByText(/You're offline/)).toBeNull();
});

it("says a calendar can't be read, and doesn't call the day free", async () => {
  jess([{ ...OUTLINE, done: true }], [], {
    calendars: [calendar("Work", { problem: "unreachable" })],
    events: [event("Lunch", at(9), at(10))],
  });
  renderAt("/today");
  expect(await screen.findByText(/I can't read your Work calendar/)).toBeInTheDocument();
  await title("Thursday 17/12/26");
  expect(screen.queryByText(/is free/)).toBeNull();
  expect(checks()).toEqual([["Done: Outline", "true"]]);
});
