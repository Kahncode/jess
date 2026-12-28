// The Inbox's card for what a thread or a file holds (features §5b): each thing skipped or kept, where it was said, and
// the topics with nothing to do.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { thing } from "@/test/fake-review";
import { capture } from "@/test/fake-captures";
import { fakeEventSource } from "@/test/fakes";

type Thing = Schemas["ThingView"];

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const said = (of: Thing, position: number, excerpt: string, more: Partial<Thing> = {}): Thing => ({
  ...of,
  passage: {
    source_id: "lease",
    segment_id: `s${String(position)}`,
    name: "lease.pdf",
    label: `Page ${String(position)}`,
    excerpt,
    link: `/sources/lease?passage=${String(position)}`,
    topic: "your_task",
  },
  reading: { ...of.reading, source: { segment_id: "s", by: "Ada, in the file lease.pdf" } },
  ...more,
});

const THINGS = [
  said(
    thing("sign", "Sign the lease", "proposed", { new_project: "The flat", owner: "you" }),
    2,
    "Please sign it.",
  ),
  said(
    thing("rent", "The rent is 900", "proposed", { what: "note", fact: true }),
    4,
    "It is 900 a month.",
  ),
  said(thing("office", "Their new office", "nothing", { what: "nothing" }), 5, "We moved."),
];
const title = 'Keep these 2 from "lease.pdf"?';

function inbox(reachable = true, beside: Partial<Schemas["CaptureBeside"]> = {}) {
  const changed: unknown[] = [];
  const found = card(
    "found",
    { template: "confirm", title, line: null, yes_label: "Keep them all", no_label: "Skip all" },
    {
      kind: "captures.proposals",
      beside: {
        kind: "capture",
        capture_id: "note",
        outside: true,
        said: ["a", "b"],
        source: "lease.pdf",
        thread: false,
        projects: 0,
        ...beside,
      },
    },
  );
  const review = {
    capture: capture("note", { source: "file", state: "sorted", outside: true }),
    change_set_id: null,
    things: THINGS,
  };
  const { state } = fakeJess([found], {
    "GET /api/captures/*/review": () =>
      reachable ? Response.json(review) : Response.json({ error: "x" }, { status: 503 }),
    "PATCH /api/captures/*/things/*": (url, { body }) => {
      changed.push([url.pathname, body]);
      return Response.json({ change_set_id: "c", summary: "Added", value: review });
    },
  });
  renderAt("/inbox");
  return { state, changed };
}

it("keeps what you don't skip in one answer, with the way to each passage and to what it left", async () => {
  const { state, changed } = inbox();
  await screen.findByRole("button", { name: "Skip Sign the lease" });
  const region = screen.getByRole("region", { name: title });
  expect(within(region).getByRole("list", { name: "The flat" })).toHaveTextContent(
    "Sign the lease",
  );
  expect(within(region).getByText("Nothing is added until you say so.")).toBeVisible();
  expect(within(region).getByText(/^A fact, Ada says so/)).toBeVisible();
  expect(
    within(region).getByRole("link", { name: "Page 2. Open where it was said: Sign the lease" }),
  ).toHaveAttribute("href", "/sources/lease?passage=2");
  expect(screen.getByText("Please sign it.").closest(".outside")).toHaveTextContent(
    "lease.pdf, Page 2",
  );
  expect(screen.getByRole("button", { name: /^2 things from "lease.pdf"/ })).toBeInTheDocument();

  fireEvent.click(screen.getByText("1 topic with nothing to do"));
  fireEvent.click(screen.getByRole("button", { name: "Add it as a task: Their new office" }));
  await waitFor(() => {
    expect(changed).toEqual([["/api/captures/note/things/office", { what: "task" }]]);
  });

  fireEvent.click(within(region).getByRole("button", { name: "Skip The rent is 900" }));
  fireEvent.click(within(region).getByRole("button", { name: /^Keep 1/ }));
  await waitFor(() => {
    expect(state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "confirm", confirmed: true, left_out: ["rent"] },
    ]);
  });
});

it("shows a thread in the list as emails, with how many of your projects it is about", async () => {
  inbox(true, { source: "Next quarter", thread: true, projects: 3 });
  const row = await screen.findByRole("button", { name: /^2 things from "Next quarter"/ });
  expect(row).toHaveTextContent("For 3 of your projects");
  expect(row.querySelector("use")).toHaveAttribute("href", "#mail");
});

it.each([
  ["2026-12-02T09:00:00Z", "2026-12-17T08:00:00Z", 14, "14 emails, 02/12 to today."],
  ["2025-12-02T09:00:00Z", "2026-12-16T08:00:00Z", 3, "3 emails, 02/12/25 to yesterday."],
  ["2026-12-17T08:00:00Z", "2026-12-17T08:00:00Z", 1, "1 email, today."],
])("says how many emails it read, from %s to %s", async (first_at, last_at, emails, words) => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T12:00:00Z") });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  inbox(true, { source: "Next quarter", thread: true, read: { emails, first_at, last_at } });
  const until = "Nothing is added until you say so.";
  expect(await screen.findByText(`${words} ${until}`)).toBeVisible();
});

it("asks the plain question while what was found can't be read", async () => {
  const { state } = inbox(false);
  fireEvent.click(await screen.findByRole("button", { name: /^Skip all/ }));
  await waitFor(() => {
    expect(state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "confirm", confirmed: false },
    ]);
  });
});
