// The chat that the time of a task you do together opens (daily-3-talk.js, "A task together").

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { chat, fakeChats, listed, said, work } from "@/test/fake-chats";
import { FakeEventSource } from "@/test/fakes";
import { item } from "@/test/items";

const TIME = { starts_at: "2026-12-17T14:00:00Z", ends_at: "2026-12-17T15:00:00Z" };
const LATER = { starts_at: "2026-12-18T10:00:00Z", ends_at: "2026-12-18T11:00:00Z" };
const TITLE = "Write the workshop exercises";

beforeEach(() => {
  vi.stubGlobal("EventSource", FakeEventSource);
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T14:06:00Z") });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function opened(fits: object[] = [LATER]) {
  const first = said("m1", "I drafted three exercises. Shall we shorten the second?", {
    created_at: TIME.starts_at,
    work: work({ prepared_at: "2026-12-17T01:02:00Z" }),
  });
  const ok = () => Response.json({ change_set_id: "c1", summary: "Done", value: null });
  return fakeChats(
    {
      chats: {
        a: chat("a", {
          title: TITLE,
          items: [{ id: "t1", title: TITLE }],
          messages: [first],
          made: { name: "The exercises", text: "1. The one-line pitch", so_far: false },
          together: { item_id: "t1", done: false, block_id: "b1", ...TIME },
        }),
      },
      list: [listed("a", TITLE, { together_until: TIME.ends_at, updated_at: TIME.starts_at })],
    },
    {
      "GET /api/items/*": () => Response.json(item("t1", { title: TITLE, owner: "together" })),
      "GET /api/blocks/*/place": () =>
        Response.json({ why: null, late: false, needed_by: [], after: [], fits }),
      "POST /api/blocks/*/move": async (_, { body }) => {
        moved.push(await body);
        return ok();
      },
      "POST /api/items/*/complete": (url) => {
        moved.push(url.pathname);
        return ok();
      },
    },
  );
}
const moved: unknown[] = [];
beforeEach(() => {
  moved.length = 0;
});

const beside = () => screen.findByRole("complementary", { name: "The exercises" });

it("shows what was prepared, its time, and where it is in the list", async () => {
  opened();
  renderAt("/chats?open=a");
  const panel = within(await beside());
  expect(await screen.findByText("Prepared this morning")).toBeInTheDocument();
  expect(panel.getByText("The one-line pitch")).toBeInTheDocument();
  expect(await panel.findByText("Together")).toBeInTheDocument();
  expect(panel.getByText(/^Today .+ to /)).toBeInTheDocument();
  expect(await screen.findByText(/^Together, until /)).toBeInTheDocument();
});

it("closes the task, or moves it to its first other free time", async () => {
  opened();
  renderAt("/chats?open=a");
  const panel = within(await beside());
  fireEvent.click(panel.getByRole("button", { name: "Find another time" }));
  await waitFor(() => {
    expect(moved).toEqual([LATER]);
  });
  const done = panel.getByRole("button", { name: "It's done" });
  await waitFor(() => {
    expect(done).toBeEnabled();
  });
  fireEvent.click(done);
  await waitFor(() => {
    expect(moved).toContain("/api/items/t1/complete");
  });
});

it("says so when no other time is free", async () => {
  opened([]);
  renderAt("/chats?open=a");
  fireEvent.click(within(await beside()).getByRole("button", { name: "Find another time" }));
  expect(await screen.findByText(/^I found no other free time/)).toBeInTheDocument();
  expect(moved).toEqual([]);
});
