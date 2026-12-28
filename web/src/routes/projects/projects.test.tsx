import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { NextStep as Next } from "@/routes/projects/data";
import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource, held, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

// Thursday 17/12/26, noon
const NOW = new Date("2026-12-17T12:00:00Z");

const LABEL = {
  id: "l1",
  name: "Home",
  state: "in_use",
  created_at: "2026-12-01T00:00:00Z",
} as const;
const items = () =>
  new FakeItems([
    item("p1", { title: "Workshop", preset: "project" }),
    item("t1", { title: "Slides", parent_id: "p1" }),
    item("t2", { title: "Book the room", parent_id: "p1" }),
    item("t3", { title: "Fix the drawer", space_id: "home", labels: [LABEL] }),
  ]);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const rows = () =>
  [...document.querySelectorAll(".p-row[data-row] .p-name")].map((n) => n.textContent);
const more = async () => {
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
};

describe("Projects", () => {
  it("adds ten tasks in a row with the keyboard alone", async () => {
    const fake = new FakeItems();
    serve(fake.routes());
    renderAt("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "Add" }));
    const name = screen.getByRole("textbox", { name: "Name" });
    for (let n = 1; n <= 10; n++) {
      fireEvent.change(name, { target: { value: `Task ${String(n)}` } });
      fireEvent.submit(name);
      expect(name).toHaveValue("");
      expect(name).toHaveFocus();
    }
    await waitFor(() => {
      expect(fake.sent.filter((s) => s.path === "/api/items")).toHaveLength(10);
    });
    expect(fake.sent[9]?.body).toMatchObject({
      title: "Task 10",
      preset: "task",
      space_id: "work",
    });
    expect(await screen.findByText("Task 10")).toBeInTheDocument();
  });

  it("adds what was entered while the spaces load, once, when they arrive", async () => {
    const fake = new FakeItems();
    const spaces = held();
    const loaded = fake.routes()["GET /api/spaces"];
    serve(
      fake.routes({
        "GET /api/spaces": async (url, sent) => {
          await spaces.until;
          return loaded?.(url, sent) ?? new Response(null, { status: 404 });
        },
      }),
    );
    renderAt("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "Add" }));
    const name = screen.getByRole("textbox", { name: "Name" });
    fireEvent.change(name, { target: { value: "Call the plumber" } });
    fireEvent.submit(name);
    fireEvent.submit(name);
    expect(fake.sent).toEqual([]);
    spaces.release();
    expect(await screen.findByText("Call the plumber")).toBeInTheDocument();
    expect(name).toHaveValue("");
    expect(fake.sent.map((s) => s.body)).toEqual([
      expect.objectContaining({ title: "Call the plumber", space_id: "work" }),
    ]);
  });

  it("says what it couldn't add when the spaces can't be loaded, and keeps it to try again", async () => {
    const fake = new FakeItems();
    const spaces = held();
    serve(
      fake.routes({
        "GET /api/spaces": async () => {
          await spaces.until;
          return new Response(null, { status: 500 });
        },
      }),
    );
    renderAt("/projects");
    fireEvent.click(await screen.findByRole("button", { name: "Add" }));
    const name = screen.getByRole("textbox", { name: "Name" });
    const due = screen.getByLabelText("Due");
    fireEvent.change(name, { target: { value: "Call the plumber" } });
    fireEvent.change(due, { target: { value: "2026-12-20" } });
    fireEvent.submit(name);
    fireEvent.change(name, { target: { value: "Paint the hallway" } });
    fireEvent.submit(name);
    spaces.release();
    const warning = await screen.findByText(/I couldn't add/);
    await waitFor(() => {
      expect(warning).toHaveTextContent('"Call the plumber", "Paint the hallway"');
    });
    expect(name).toHaveValue("Call the plumber");
    expect(due).toHaveValue("2026-12-20");

    serve(fake.routes());
    fireEvent.submit(name);
    await waitFor(() => {
      expect(warning).not.toHaveTextContent("Call the plumber");
    });
    expect(await screen.findByText("Call the plumber")).toBeInTheDocument();
  });

  it("keeps its filters in the address, and the space in the switcher, also after a reload", async () => {
    serve(items().routes({ "GET /api/labels": () => Response.json([LABEL]) }));
    const first = renderAt("/projects");
    await screen.findByText("Fix the drawer");
    fireEvent.click(screen.getByRole("button", { name: "Space" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Work" }));
    await waitFor(() => {
      expect(rows()).toEqual(["Slides", "Book the room"]);
    });
    expect(first.router.state.location.search).toEqual({ space: "work" });
    expect(localStorage.getItem("jess-space")).toBe("work");
    first.unmount();

    const shared = renderAt("/projects?space=home&label=l1");
    expect(await screen.findByRole("button", { name: /Label: Home/ })).toBeInTheDocument();
    expect(rows()).toEqual(["Fix the drawer"]);
    fireEvent.click(screen.getByRole("button", { name: /Space: Home/ }));
    await waitFor(() => {
      expect(shared.router.state.location.search).toEqual({ label: "l1" });
    });
  });

  it("says an open task is open, and done once it is ticked", async () => {
    serve(items().routes());
    renderAt("/projects");
    const box = await screen.findByRole("button", { name: "Done: Slides" });
    expect(box).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(box);
    await waitFor(() => {
      expect(box).toHaveAttribute("aria-pressed", "true");
    });
  });

  it("moves with j and k, finishes the open task with d, and opens its page with Enter", async () => {
    const fake = items();
    serve(fake.routes());
    const { router } = renderAt("/projects");
    await screen.findByRole("heading", { name: "Slides", level: 2 });
    act(() => {
      fireEvent.keyDown(document.body, { key: "j", code: "KeyJ" });
    });
    expect(
      await screen.findByRole("heading", { name: "Book the room", level: 2 }),
    ).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: "d", code: "KeyD" });
    await waitFor(() => {
      expect(fake.sent).toContainEqual(expect.objectContaining({ path: "/api/items/t2/complete" }));
    });
    expect(await screen.findByRole("button", { name: "Done: Book the room" })).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: "Enter", code: "Enter" });
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/projects/t2");
    });
  });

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

  it("asks before finishing a project with open tasks, and Keep the project open changes nothing", async () => {
    const fake = items();
    serve(fake.routes());
    renderAt("/projects?open=p1");
    await more();
    fireEvent.click(screen.getByRole("menuitem", { name: "Finish the project" }));
    const asking = await screen.findByRole("group", { name: "Finishing" });
    expect(asking).toHaveTextContent("2 tasks are still open");
    fireEvent.click(within(asking).getByRole("button", { name: "Keep the project open" }));
    expect(screen.queryByRole("group", { name: "Finishing" })).toBeNull();
    expect(fake.sent.map((s) => s.body)).toEqual([{ drop_open: false }]);
    expect(fake.items.get("p1")?.status).toBe("not_started");

    await more();
    fireEvent.click(screen.getByRole("menuitem", { name: "Finish the project" }));
    fireEvent.click(await screen.findByRole("button", { name: "Drop them" }));
    await waitFor(() => {
      expect(fake.sent.at(-1)?.body).toEqual({ drop_open: true });
    });
  });

  it("keeps both versions when the notes changed elsewhere, also after a reload", async () => {
    const fake = items();
    fake.saveBody("t1", "Two quotes are in.");
    serve(fake.routes());
    const first = renderAt("/projects/t1");
    const notes = await screen.findByRole("region", { name: "Notes" });
    fireEvent.click(within(notes).getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Notes, in Markdown" }), {
      target: { value: "Two quotes are in. I prefer the second." },
    });
    fake.saveBody("t1", "Two quotes are in. The first takes the old one away.");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("group", { name: "Yours" })).toHaveTextContent(
      "I prefer the second.",
    );
    first.unmount();

    renderAt("/projects/t1");
    expect(await screen.findByRole("group", { name: "Yours" })).toHaveTextContent(
      "I prefer the second.",
    );
    expect(screen.getByRole("group", { name: "Saved since" })).toHaveTextContent(
      "takes the old one away",
    );
    fireEvent.click(screen.getByRole("button", { name: "Keep yours" }));
    await waitFor(() => {
      expect(fake.items.get("t1")?.body).toBe("Two quotes are in. I prefer the second.");
    });
    const saved = await screen.findByRole("region", { name: "Notes" });
    expect(within(saved).getByRole("button", { name: "Edit" })).toBeInTheDocument();
  });

  it("shows a change made elsewhere without replacing what you are typing", async () => {
    const fake = items();
    serve(fake.routes());
    renderAt("/projects/t1");
    const log = await screen.findByRole("textbox", { name: "Write in the log" });
    fireEvent.change(log, { target: { value: "Half written" } });
    const slides = fake.items.get("t1");
    if (slides) slides.title = "Slides, first pass";
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["change_sets", "items"] });
    });
    expect(
      await screen.findByRole("heading", { name: "Slides, first pass", level: 1 }),
    ).toBeInTheDocument();
    expect(log).toHaveValue("Half written");
  });
});
