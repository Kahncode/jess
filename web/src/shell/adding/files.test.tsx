// Attaching files of any kind (features §5b): on the device first, sent with how far they are, once each.

import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeCaptures } from "@/test/fake-captures";
import { setOnline } from "@/test/fake-jess";
import { readsSource, source } from "@/test/fake-sources";
import { FakeEventSource, fakeEventSource, held } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  onlineManager.setOnline(true);
});

const file = (name: string, content = "invented words", type = "") =>
  Object.assign(new File([content], name, { type }), {
    arrayBuffer: () => Promise.resolve(new TextEncoder().encode(content).buffer),
  });
const lines = () => within(screen.getByRole("list", { name: "Just added" }));

async function openPanel() {
  const view = renderAt("/chats");
  await screen.findByRole("button", { name: "Add something" });
  fireEvent.keyDown(document.body, { key: "q", code: "KeyQ" });
  await screen.findByRole("dialog", { name: "Add" });
  return view;
}

it("sends each file attached with how far it is, then follows Jess reading it", async () => {
  let there = source("any", { state: "waiting" });
  const jess = fakeCaptures({ "GET /api/sources/*": readsSource(() => there) });
  const answer = held();
  jess.slow = answer.until;
  await openPanel();
  fireEvent.change(screen.getByLabelText("Files to attach"), {
    target: { files: [file("lease.pdf"), file("tools.zip")] },
  });

  const progress = await lines().findByRole("progressbar", { name: "Sending lease.pdf" });
  expect(progress).toHaveAttribute("aria-valuenow", "50");
  expect(lines().getByText("tools.zip")).toBeVisible();
  jess.slow = null;
  answer.release();
  await waitFor(() => {
    expect(lines().getAllByText("Reading it")).toHaveLength(2);
  });

  there = { ...there, state: "unreadable" };
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["sources"] });
  });
  await waitFor(() => {
    expect(lines().getAllByText(/I couldn't work out how to read this kind of file/)).toHaveLength(
      2,
    );
  });
  expect(lines().getByRole("button", { name: "Open tools.zip" })).toBeVisible();
});

it("sends a picture with how far it is too", async () => {
  const jess = fakeCaptures();
  const answer = held();
  jess.slow = answer.until;
  await openPanel();
  fireEvent.change(screen.getByLabelText("Files to attach"), {
    target: { files: [file("photo.png", "x", "image/png")] },
  });
  expect(await lines().findByRole("progressbar", { name: "Sending photo.png" })).toBeVisible();
  jess.slow = null;
  answer.release();
  expect(await lines().findByText("Sorting")).toBeVisible();
});

it("starts an upload that was cut off again by itself, as the same file", async () => {
  const jess = fakeCaptures({ "GET /api/sources/*": readsSource(() => source("any")) });
  const cut = held();
  // Jess has it, but its answer never comes back
  jess.slow = cut.until.then(() => {
    throw new TypeError("Failed to fetch");
  });
  await openPanel();
  fireEvent.drop(screen.getByRole("dialog", { name: "Add" }), {
    dataTransfer: { files: [file("lease.pdf")], types: ["Files"] },
  });
  await lines().findByRole("progressbar");
  jess.offline = true;
  setOnline(false);
  cut.release();
  expect(await lines().findByText("Saved here")).toBeVisible();

  jess.slow = null;
  jess.offline = false;
  setOnline(true);
  expect(await lines().findByText("Read and kept")).toBeVisible();
  await waitFor(() => {
    expect(jess.sent).toHaveLength(2);
  });
  expect(jess.captures).toHaveLength(1);
  expect(new Set(jess.sent.map(({ key }) => key)).size).toBe(1);
});

it("says a file is gone only when Jess says so, and asks again while it doesn't answer", async () => {
  let status = 503;
  fakeCaptures({
    "GET /api/sources/*": () =>
      Response.json({ error: status === 404 ? "not_found" : "updating" }, { status }),
  });
  const { queryClient } = await openPanel();
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"], shouldAdvanceTime: true });
  fireEvent.change(screen.getByLabelText("Files to attach"), {
    target: { files: [file("lease.pdf")] },
  });
  await waitFor(() => {
    const read = queryClient.getQueryCache().find({ queryKey: ["source"], exact: false });
    expect(read?.state.status).toBe("error");
  });
  expect(lines().getByText("Reading it")).toBeVisible();

  status = 404;
  act(() => {
    vi.advanceTimersByTime(5_000);
  });
  expect(await lines().findByText("I don't have it any more")).toBeVisible();
});
