// What Jess made of a note (daily-5-capture.js: After a note, Shared from Android), and its questions in the Inbox
// (daily-1-items.js, "The party or the market?").

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { asking, fakeReview, thing } from "@/test/fake-review";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

const PARTY = "The party or the market?";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T12:00:00Z") });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const press = (name: string | RegExp, within_ = screen as Pick<typeof screen, "getByRole">) => {
  fireEvent.click(within_.getByRole("button", { name }));
};
const found = () => [
  thing("train", "Book the train for ski week", "added", { estimate_min: 10 }),
  thing("invoice", "Ask Marta about the invoice", "matched"),
  asking(thing("saturday", "The thing for Saturday", "asked"), PARTY, ["The party", "The market"]),
];
const listed = () =>
  within(screen.getByRole("list", { name: "Added" }))
    .getAllByRole("listitem")
    .map((row) => row.querySelector(".text > span")?.textContent);

it("asks what is unclear first, then lists what is added, and an answer moves its thing there", async () => {
  const { jess } = fakeReview(found());
  const { router, unmount } = renderAt("/added/note");
  expect(await screen.findByRole("heading", { name: "3 things from your note" })).toBeVisible();
  expect(screen.getByText(/Two are added, one needs you\./)).toBeVisible();
  const question = screen.getByRole("heading", { name: PARTY });
  const list = screen.getByRole("list", { name: "Added" });
  expect(question.compareDocumentPosition(list)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  expect(listed()).toEqual(["Book the train for ski week", "Ask Marta about the invoice"]);

  press("Read the note");
  expect(screen.getByText(/And the thing for Saturday\./)).toBeVisible();

  press("The party");
  await waitFor(() => {
    expect(jess.writes[0]?.[1]).toMatchObject({ answer: { template: "choose", option: "0" } });
  });
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
  });
  await waitFor(() => {
    expect(listed()).toContain("The thing for Saturday");
    expect(screen.queryByRole("heading", { name: PARTY })).toBeNull();
  });

  // Gone from the Inbox too
  await act(() => router.navigate({ to: "/inbox" }));
  expect(await screen.findByText("Nothing needs you.")).toBeVisible();
  unmount();
});

it("shows a question left for later in the Inbox, with what was said and is sorted, and takes its answer there", async () => {
  fakeReview(found());
  const { router } = renderAt("/added/note");
  await screen.findByRole("heading", { name: PARTY });
  press("Later");
  expect(await screen.findByText("No rush")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Later" })).toBeNull();

  await act(() => router.navigate({ to: "/inbox" }));
  await screen.findByRole("heading", { name: "What you said" });
  const aside = within(screen.getByRole("complementary"));
  expect(aside.getByText(/Your voice note, today/)).toBeVisible();
  expect(aside.getByText("the thing for Saturday").tagName).toBe("B");
  expect(aside.getByText("Book the train for ski week")).toBeVisible();

  press(/^The market/);
  expect(await screen.findByText("Nothing needs you.")).toBeVisible();
  await act(() => router.navigate({ to: "/added/$captureId", params: { captureId: "note" } }));
  await screen.findByRole("heading", { name: "3 things from your note" });
  expect(screen.queryByRole("heading", { name: PARTY })).toBeNull();
});

it("undoes all of it, or says that one was changed since", async () => {
  const changed = () => Response.json({ error: "changed_since" }, { status: 409 });
  const refused = fakeReview(found(), {}, { "POST /api/captures/*/undo": changed });
  const { unmount } = renderAt("/added/note");
  await screen.findByRole("list", { name: "Added" });
  press("Undo all");
  expect(await screen.findByText(/You changed one of these since/)).toBeVisible();
  expect(listed()).toHaveLength(2);
  expect(refused.it.state).toBe("sorted");
  unmount();

  fakeReview(found());
  renderAt("/added/note");
  await screen.findByRole("list", { name: "Added" });
  press("Undo all");
  expect(
    await screen.findByText("Nothing of it is in your lists. The note is kept."),
  ).toBeVisible();
  expect(screen.queryByRole("list", { name: "Added" })).toBeNull();
  expect(screen.getByRole("button", { name: "Sort it again" })).toBeVisible();
});

it("changes one: its page when it is new, or another one when it was taken for one there", async () => {
  const { jess } = fakeReview(found());
  const { router } = renderAt("/added/note");
  await screen.findByRole("list", { name: "Added" });
  press("Change Ask Marta about the invoice");
  press("Add it as another one");
  await waitFor(() => {
    expect(jess.writes).toEqual([["PATCH /api/captures/note/things/invoice", { same_as: null }]]);
  });
  press("Change Book the train for ski week");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/projects/item-train");
  });
});

it("adds nothing found in what was shared before Keep, and leaves out what you skip", async () => {
  const text = "Museum trip. Please pay €14 and return the signed form.";
  const { jess } = fakeReview(
    [
      thing("pay", "Pay for the school trip", "proposed", { estimate_min: 5, due: "2026-12-18" }),
      thing("sign", "Sign the form", "proposed"),
    ],
    { source: "shared", outside: true, text },
  );
  renderAt("/added/note");
  expect(await screen.findByRole("heading", { name: "2 things in what you shared" })).toBeVisible();
  expect(screen.getByText(/Nothing is added until you say so/)).toBeVisible();
  expect(screen.getByText(/^Task · 5 min · due /)).toBeVisible();
  expect(screen.getByText(text).closest(".outside")).toHaveTextContent(/What you shared, today/);
  expect(screen.queryByRole("list", { name: "Added" })).toBeNull();

  press("Skip Sign the form");
  expect(jess.writes).toEqual([]);
  press("Keep 1");
  await waitFor(() => {
    expect(listed()).toEqual(["Pay for the school trip"]);
  });
  expect(jess.writes).toEqual([
    ["POST /api/captures/note/accept", { thing_ids: ["pay"] }],
    ["POST /api/captures/note/skip", { thing_ids: ["sign"] }],
  ]);
});

it("follows Jess as it writes down and sorts a recording, and says why when it can't", async () => {
  const { jess, it: note } = fakeReview([], { state: "waiting", text: null });
  renderAt("/added/note");
  expect(await screen.findByText("Writing down what you said")).toBeVisible();
  const goesOn = (change: Partial<typeof note>) => {
    Object.assign(note, change);
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["captures"] });
    });
  };
  goesOn({ state: "to_sort", text: "Book the train", failure: "no_credit", why: "No credit left" });
  expect(await screen.findByText("No credit left")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try now" })).toBeVisible();
  jess.things.note = [thing("train", "Book the train", "added")];
  goesOn({ state: "sorted", failure: null, why: null });
  expect(await screen.findByRole("heading", { name: "1 thing from your note" })).toBeVisible();
});
