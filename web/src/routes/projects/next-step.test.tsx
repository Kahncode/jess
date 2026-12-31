import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";
import type { NextStep as Next } from "./data";

beforeEach(() => {
  // Thursday 17/12/26, noon
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T12:00:00Z") });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("What comes next, and what is left alone", () => {
  it("says what comes next under a project and on its page, or why nothing does", async () => {
    const one = { id: "t1", title: "Slides", starts_at: "2026-12-17T15:00:00", on_date: null };
    const next = (more: Partial<Next>) => ({
      state: "none" as const,
      step: null,
      waiting_on: [],
      blocked_by: [],
      ...more,
    });
    const progress = {
      ...{ done: 0, total: 1, open: 1, estimate_done_min: 0, estimate_total_min: 0 },
      ...{ done_last_7_days: 0, done_last_30_days: 0, added_last_7_days: 0 },
    };
    const wait = (who: string) => ({ item_id: who, who });
    const project = (id: string, step: Partial<Next>) =>
      item(id, {
        preset: "project",
        progress,
        next_step: next(step),
      });
    const fake = new FakeItems([
      project("p1", { state: "step", step: one }),
      project("p2", { state: "waiting", waiting_on: ["Marta", "Paul", "Anna"].map(wait) }),
      project("p3", { state: "blocked", blocked_by: [{ id: "x", title: "Get the permit" }] }),
      project("p4", { state: "none" }),
    ]);
    serve(fake.routes());
    renderAt("/projects?open=p1");
    const page = await screen.findByRole("region", { name: "Progress" });
    expect(page).toHaveTextContent("Next: Slides, Today 03:00 PM");
    const lines = [...document.querySelectorAll(".p-group .p-nextstep")].map((n) => n.textContent);
    expect(lines).toEqual([
      "Next: Slides, Today 03:00 PM",
      "Next: waiting on Marta, Paul and 1 more",
      'Next: after "Get the permit"',
      "Next: nothing yet",
    ]);
  });

  it.each([
    ["until its time", 60_000, true],
    ["no longer once it is past", -60_000, false],
  ])("says that another agent is on it, %s", async (_, ahead, shown) => {
    const until = new Date(Date.now() + ahead).toISOString();
    const link = "https://example.com/work/1";
    const working = { key_id: "k1", name: "Claude Code", link, until };
    serve(new FakeItems([item("t1", { agent_at_work: working })]).routes());
    renderAt("/projects/t1");

    await screen.findByRole("heading", { name: "Log" });
    expect(screen.queryAllByText(/^Claude Code is working on it/)).toHaveLength(shown ? 1 : 0);
    const links = screen.queryAllByRole("link").map((each) => each.getAttribute("href"));
    expect(links.includes(link)).toBe(shown);
  });

  it.each([
    [
      "at work",
      { state: "working", held_by: null, doing: "Reading" },
      "I'm working on it: Reading",
    ],
    ["held", { state: "held", held_by: "limit", doing: null }, /^I reached a spending limit/],
  ] as const)("says what Jess does on it, %s", async (_, at, says) => {
    const jess_at_work = { ...at, since: new Date().toISOString() };
    serve(new FakeItems([item("t1", { jess_at_work })]).routes());
    renderAt("/projects/t1");
    expect(await screen.findByText(says)).toBeVisible();
  });

  it("says what you asked to be left alone, and takes it back on its page", async () => {
    const fake = new FakeItems([item("t1", { title: "Learn the cello", left_alone: true })]);
    serve(fake.routes());
    renderAt("/projects/t1");
    fireEvent.click(await screen.findByRole("button", { name: "Bring it up again" }));
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: "Bring it up again" })).toBeNull();
    });
    expect(fake.sent.map((s) => s.path)).toEqual(["/api/items/t1/bring-up-again"]);
  });
});
