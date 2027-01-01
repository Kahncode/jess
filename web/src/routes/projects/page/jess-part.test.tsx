import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, FakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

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

const part = async () => within(await screen.findByRole("region", { name: "Jess on this task" }));
const show = (...given: Parameters<typeof item>) => {
  const fake = new FakeItems([item(...given)]);
  serve(fake.routes());
  renderAt(`/projects/${given[0]}`);
  return fake;
};

it("follows its work as it starts, asks and ends, and shows what it made", async () => {
  const fake = show("t1", { owner: "jess" });
  expect((await part()).getByText("Nothing planned here.")).toBeInTheDocument();
  const since = new Date().toISOString();
  const now = (more: object) => {
    Object.assign(fake.items.get("t1") ?? {}, more);
    FakeEventSource.latest().emit("changed", { tables: ["item_work"] });
  };

  now({ jess_at_work: { state: "working", held_by: null, doing: "Reading a page", since } });
  expect(await screen.findByText("Reading a page")).toBeInTheDocument();
  now({ jess_at_work: { state: "waiting", held_by: null, doing: null, since } });
  expect(await (await part()).findByRole("link", { name: "Inbox" })).toBeInTheDocument();
  now({ jess_at_work: null, jess_made: { text: "1. The **first**", at: since } });
  const made = await screen.findByRole("region", { name: "What I made" });
  expect(within(made).getByText("first")).toBeInTheDocument();
});

it("takes the task over, and gives it back", async () => {
  const fake = show("t1", { owner: "jess" });
  fireEvent.click((await part()).getByRole("button", { name: "I'll do it" }));
  fireEvent.click(await screen.findByRole("button", { name: "Give it to Jess" }));
  await screen.findByRole("button", { name: "I'll do it" });
  expect(fake.sent.map(({ body }) => body)).toEqual([{ owner: "you" }, { owner: "jess" }]);
});

it("puts off who it chases by a week, then pauses with that on hold, and resumes", async () => {
  const wait = { who: "Mr. Brandt", what: "Access", chase_on: "2026-12-18" };
  const fake = show("t1", { status: "waiting", wait: wait as never });
  fireEvent.click((await part()).getByRole("button", { name: /^Skip: Chase Mr. Brandt/ }));
  await waitFor(() => {
    expect(fake.sent[0]?.body).toEqual({ ...wait, chase_on: "2026-12-25" });
  });

  fireEvent.click((await part()).getByRole("button", { name: "Pause Jess here" }));
  expect(await screen.findByText(/^Paused since/)).toBeInTheDocument();
  expect(screen.getByText("On hold: chase Mr. Brandt.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Skip/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Resume Jess here" }));
  expect(await screen.findByRole("button", { name: "Pause Jess here" })).toBeInTheDocument();
});
