import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Formatter } from "@/lib/format";
import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";
import type { TimedItem, TimelineData } from "./data";
import { grouped } from "./layout";
import { roomOf } from "./words";

// Thursday 17/12/26, noon
const NOW = new Date(2026, 11, 17, 12);
const at = (day: number, hour = 9) => new Date(2026, 11, day, hour).toISOString();

const idOf = (title: string) => title.replaceAll(" ", "-");
const timed = (title: string, more: Partial<TimedItem> = {}): TimedItem => ({
  id: idOf(title),
  title,
  preset: "task",
  status: "not_started",
  project_id: "Workshop",
  starts_at: null,
  ends_at: null,
  on_date: null,
  waiting_on: null,
  due: null,
  after: [],
  latest: null,
  ...more,
});

const laidOut = (): TimelineData => ({
  projects: [timed("Workshop", { preset: "project", project_id: null })],
  items: [
    timed("Slides", {
      starts_at: at(18),
      ends_at: at(18, 11),
      latest: { id: "Run-through", title: "Run-through", ends_at: at(19, 12), due: "2026-12-22" },
    }),
    timed("Run-through", {
      starts_at: at(21),
      ends_at: at(21, 10),
      due: "2026-12-22",
      after: [{ id: "Slides", title: "Slides", done: false }],
      latest: { id: "Run-through", title: "Run-through", ends_at: at(21, 10), due: "2026-12-22" },
    }),
    timed("Next year", { starts_at: at(60), ends_at: at(60, 10) }),
    timed("Invite the guests", { due: "2026-12-29" }),
  ],
});

function shown(data: TimelineData, address = "/projects/timeline") {
  const titles = [...data.projects, ...data.items].map((each) => each.title);
  const fake = new FakeItems(titles.map((title) => item(idOf(title), { title })));
  const asked: string[] = [];
  serve(
    fake.routes({
      "GET /api/plan/timeline": (url) => {
        asked.push(url.search);
        return Response.json(data);
      },
    }),
  );
  return { asked, ...renderAt(address) };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Projects on a timeline", () => {
  it("says each item's times, room and what it waits for, and opens it", async () => {
    shown(laidOut());
    const row = await screen.findByRole("button", { name: /^Run-through/ });
    expect(row).toHaveAccessibleName(/After "Slides"/);
    expect(screen.getByRole("button", { name: /^Slides/ })).toHaveAccessibleName(/1 day of room/);
    expect(document.querySelectorAll(".p-bar.planned.short")).toHaveLength(1);
    fireEvent.click(row);
    const details = screen.getByRole("region", { name: "Details" });
    expect(
      await within(details).findByRole("heading", { name: "Run-through" }),
    ).toBeInTheDocument();
    expect(row).toHaveAttribute("aria-current", "true");
  });

  it("keeps what has no time in its lane, and what is outside the days shown in its row", async () => {
    shown(laidOut());
    expect(await screen.findByRole("button", { name: /^Next year/ })).toBeInTheDocument();
    expect(document.querySelector('.p-outside[data-side="after"]')).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "No time yet, 1" }));
    const lane = screen.getByRole("list", { name: "No time yet" });
    fireEvent.click(within(lane).getByRole("button", { name: /^Invite the guests Workshop/ }));
    expect(await screen.findByRole("heading", { name: "Invite the guests" })).toBeInTheDocument();
  });

  it("goes through every item with the keys, the lane's too", async () => {
    const { router } = shown(laidOut());
    await screen.findByRole("button", { name: /^Slides/ });
    const opened: string[] = [];
    for (let n = 0; n < 3; n++) {
      fireEvent.keyDown(document.body, { key: "j", code: "KeyJ" });
      await waitFor(() => {
        expect(router.state.location.search).not.toMatchObject({ open: opened.at(-1) ?? "" });
        expect(router.state.location.search).toHaveProperty("open");
      });
      opened.push((router.state.location.search as { open: string }).open);
    }
    expect(opened).toEqual(["Run-through", "Next-year", "Invite-the-guests"]);
  });

  it("asks for what the list's filters find, and keeps them when you go to the list", async () => {
    const { asked, router } = shown(
      laidOut(),
      "/projects/timeline?space=home&status=waiting&scale=2w",
    );
    await screen.findByRole("button", { name: /^Slides/ });
    expect(asked).toEqual(["?space_id=home&status=waiting"]);
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/projects");
    });
    expect(router.state.location.search).toEqual({ space: "home", status: "waiting" });
  });

  it("moves an item planned again without a reload", async () => {
    const data = laidOut();
    shown(data);
    await screen.findByRole("button", { name: /^Slides/ });
    const bar = () => document.querySelector<HTMLElement>(".p-lane .p-bar")?.style.left;
    const before = bar();
    Object.assign(data.items[0] ?? {}, { starts_at: at(20), ends_at: at(20, 11) });
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["blocks"] });
    });
    await waitFor(() => {
      expect(bar()).not.toBe(before);
    });
  });
});

it("keeps for the lane the projects with nothing in them, nor in those they hold", () => {
  const project = (title: string, more: Partial<TimedItem> = {}) =>
    timed(title, { preset: "project", project_id: null, ...more });
  const planned = { starts_at: at(18), ends_at: at(18, 11) };
  const data = {
    projects: [
      project("Programme"),
      project("Part", { project_id: "Programme" }),
      project("Empty"),
      project("Waiting", { status: "waiting", waiting_on: "Marta", ...planned }),
    ],
    items: [timed("Invite", { project_id: "Part" })],
  };
  const { groups, unplanned } = grouped(data, new Formatter("en-GB"), NOW);
  expect(unplanned.map((each) => each.title)).toEqual(["Invite", "Empty"]);
  expect(groups.map((each) => each.project?.title)).toEqual(["Waiting"]);
});

describe("how much room an item has", () => {
  const latest = (ends_at: string, more = {}) => ({
    id: "Send it",
    title: "Send it",
    ends_at,
    due: "2026-12-22",
    ...more,
  });
  it.each([
    ["days of it", latest(at(21, 12)), "3 days of room", false],
    ["one day", latest(at(19, 12)), "1 day of room", true],
    ["less than a day", latest(at(19, 9)), "Less than a day of room", true],
    ["none", latest(at(18, 10)), "No room", true],
    ["late", latest(at(16, 9)), "2 days late", true],
  ])("says %s", (_, limit, words, tight) => {
    const planned = timed("Draft", { starts_at: at(18), ends_at: at(18, 10), latest: limit });
    expect(roomOf(new Formatter("en-GB"), planned, NOW)).toMatchObject({ words, tight });
  });

  it("counts a day as one when the clocks change in it", () => {
    const format = new Formatter("en-GB", "Europe/Brussels");
    const limit = latest("2027-03-28T10:00:00Z");
    const planned = timed("Draft", {
      starts_at: "2027-03-27T10:00:00Z",
      ends_at: "2027-03-27T11:00:00Z",
      latest: limit,
    });
    expect(roomOf(format, planned, NOW)?.words).toBe("1 day of room");
  });
});
