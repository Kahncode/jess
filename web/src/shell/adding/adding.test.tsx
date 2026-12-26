// Adding by typing (daily-5-capture.js: Adding, Adding offline), and what another app shared.

import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { keep, keptCaptures, newId } from "@/lib/captures-kept";
import { renderAt } from "@/test/app";
import { added, fakeCaptures } from "@/test/fake-captures";
import { setOnline } from "@/test/fake-jess";
import { FakeEventSource, fakeEventSource, held } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  // It listens to the browser only while an app is open: one closed offline would leave the next tests so
  onlineManager.setOnline(true);
});

const field = () => screen.getByRole("combobox", { name: "Add something" });
const type = (text: string) => {
  fireEvent.change(field(), { target: { value: text, selectionStart: text.length } });
};
const enter = () => {
  // As a browser does: Enter submits the form unless something took it
  if (fireEvent.keyDown(field(), { key: "Enter" })) fireEvent.submit(field());
};
const add = (text: string) => {
  type(text);
  enter();
};
const lines = () => within(screen.getByRole("list", { name: "Just added" }));

/** The app open, and the panel, by its key alone. */
async function openPanel() {
  const view = renderAt("/chats");
  await screen.findByRole("button", { name: "Add something" });
  fireEvent.keyDown(document.body, { key: "q", code: "KeyQ" });
  await screen.findByRole("dialog", { name: "Add" });
  return view;
}

it("takes the next line while the first is still on its way, and shows what each became", async () => {
  const jess = fakeCaptures();
  const first = held();
  jess.slow = first.until;
  await openPanel();

  add("Meet May on Sunday Street");
  expect(field()).toHaveValue("");
  await waitFor(() => {
    expect(jess.sent).toHaveLength(1);
  });
  add("Renew my passport");
  expect(field()).toHaveValue("");
  expect(lines().getAllByText("Saved here")).toHaveLength(2);

  jess.slow = null;
  first.release();
  await waitFor(() => {
    expect(lines().getAllByText("Sorting")).toHaveLength(2);
  });
  expect(jess.sent.map(({ body }) => body)).toMatchObject([
    // As typed: no date is read
    { text: "Meet May on Sunday Street", source: "typed", project_id: null, priority: null },
    { text: "Renew my passport" },
  ]);

  const passport = jess.captures[1];
  if (!passport) throw new Error("Jess has no second line");
  passport.state = "sorted";
  jess.things[passport.id] = [
    added({ id: "passport", space_id: "personal", parent_id: null, estimate_min: 30, due: null }),
  ];
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["captures"] });
  });
  expect(await lines().findByText("Personal · 30 min")).toBeInTheDocument();
  expect(lines().getByRole("button", { name: "Change Renew my passport" })).toBeInTheDocument();
});

it("picks a project from the list by keyboard, and takes a priority typed whole", async () => {
  const jess = fakeCaptures();
  await openPanel();
  type("Fix the gate #");
  const list = await screen.findAllByRole("option");
  expect(list.map((option) => option.textContent)).toEqual(["Home repairs", "Taxes 2026"]);

  fireEvent.keyDown(field(), { key: "ArrowDown" });
  expect(screen.getByRole("option", { name: "Taxes 2026" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  fireEvent.keyDown(field(), { key: "ArrowUp" });
  enter();
  expect(field()).toHaveValue("Fix the gate #Home repairs ");
  add("Fix the gate #Home repairs p1");

  await waitFor(() => {
    expect(jess.sent.map(({ body }) => body)).toMatchObject([
      { text: "Fix the gate", project_id: "repairs", priority: "urgent" },
    ]);
  });
});

it("sends lines typed offline once each, in order, once the app opened again with a network", async () => {
  const jess = fakeCaptures();
  const typed = Array.from({ length: 10 }, (_, i) => `Line ${String(i + 1)}`);
  const { unmount } = await openPanel();
  jess.offline = true;
  setOnline(false);
  // One wait for each line, here and as they are sent: the work of all ten in one wait is too much for a busy machine
  for (const [i, text] of typed.entries()) {
    add(text);
    await waitFor(async () => {
      expect(await keptCaptures()).toHaveLength(i + 1);
    });
  }
  expect(await screen.findByText("No network. I send these when it's back.")).toBeInTheDocument();
  expect(screen.getByLabelText("10 waiting to go")).toBeInTheDocument();
  unmount();

  jess.offline = false;
  setOnline(true);
  renderAt("/chats");
  for (const i of typed.keys())
    await waitFor(() => {
      expect(jess.sent.length).toBeGreaterThan(i);
    });
  expect(jess.sent.map(({ body }) => (body as { text: string }).text)).toEqual(typed);
  expect(new Set(jess.sent.map(({ key }) => key)).size).toBe(10);
  await waitFor(async () => {
    expect(await keptCaptures()).toEqual([]);
  });
});

it("takes a pasted text of several lines as one note, and a pasted picture, both from outside", async () => {
  const jess = fakeCaptures();
  await openPanel();
  const text = "Notes from the call\nAsk about the fence";
  fireEvent.paste(field(), { clipboardData: { files: [], getData: () => text } });
  expect(screen.getByRole("textbox", { name: "Add this as one note" })).toHaveValue(text);
  fireEvent.click(screen.getByRole("button", { name: "Add as one note" }));

  const photo = Object.assign(new File(["x"], "photo.png", { type: "image/png" }), {
    arrayBuffer: () => Promise.resolve(new ArrayBuffer(1)),
  });
  fireEvent.paste(field(), { clipboardData: { files: [photo], getData: () => "" } });
  await waitFor(() => {
    expect(jess.captures).toMatchObject([
      { source: "pasted", text },
      { source: "picture", media_type: "image/png" },
    ]);
  });
});

it("says what Jess can't take, and deletes it", async () => {
  fakeCaptures({ "POST /api/captures": () => Response.json({ detail: [] }, { status: 422 }) });
  await openPanel();
  add("Too much");
  fireEvent.click(await lines().findByRole("button", { name: "Delete Too much" }));
  await waitFor(() => {
    expect(lines().queryByText("Too much")).toBeNull();
  });
});

it("keeps what was shared while signed out, and only queues it once signed in: no chat", async () => {
  const jess = fakeCaptures({
    "GET /api/setup": () => Response.json({ fresh: false }),
  });
  jess.signedOut = true;
  await keep({ kind: "text", source: "shared", text: "Museum trip", ...newId() });
  const { router, unmount } = renderAt("/today?add=shared");
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(router.state.location.search).toEqual({ next: "/today?add=shared" });
  expect(await keptCaptures()).toHaveLength(1);
  unmount();

  jess.signedOut = false;
  const signedIn = renderAt("/today?add=shared");
  expect(await screen.findByRole("dialog", { name: "Add" })).toBeInTheDocument();
  await waitFor(() => {
    expect(jess.captures).toMatchObject([{ source: "shared", text: "Museum trip" }]);
  });
  expect(signedIn.router.state.location.href).toBe("/today");
  expect(jess.writes.filter(([what]) => /chats|decisions/.test(what))).toEqual([]);
});

it("leads from a note's line to all that came of it", async () => {
  const jess = fakeCaptures();
  const { router } = await openPanel();
  add("Renew my passport. Call the bank.");
  expect(await lines().findByText("Sorting")).toBeInTheDocument();
  const [note] = jess.captures;
  if (!note) throw new Error("Jess has no line");
  note.state = "sorted";
  jess.things[note.id] = [
    added({ id: "passport", space_id: "personal", parent_id: null, estimate_min: 30, due: null }),
    added({ id: "bank", space_id: "personal", parent_id: null, estimate_min: 5, due: null }),
  ];
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["captures"] });
  });
  expect(await lines().findByText("2 things added")).toBeInTheDocument();
  fireEvent.click(lines().getByRole("button", { name: "See Renew my passport. Call the bank." }));
  expect(await screen.findByRole("heading", { name: "2 things from your note" })).toBeVisible();
  expect(router.state.location.pathname).toBe(`/added/${note.id}`);
  expect(screen.queryByRole("dialog", { name: "Add" })).toBeNull();
});
