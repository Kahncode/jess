// An approval answered in a chat: the ten seconds with Undo, and why an answer came back, as in the Inbox.

import { act, fireEvent, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, you } from "@/test/fake-chats";
import type { Answer } from "@/test/fakes";
import { inboxTests, QUOTE } from "@/test/inbox";

inboxTests();

const MOVING: Schemas["DecisionView"] = {
  ...QUOTE,
  id: "move",
  kind: "effects.approve",
  payload: { ...QUOTE.payload, tick: "Don't ask again to move events in Work" } as never,
};

/** A chat with an approval, answered as `answer` says. */
async function approving(answer: Answer) {
  const undone: string[] = [];
  const one = chat("a", { messages: [you("m1", "Move the review")], approvals: [MOVING] });
  const jess = fakeChats(
    { chats: { a: one } },
    {
      "POST /api/decisions/*/answer": answer,
      "POST /api/activity/*/undo": (url) => {
        undone.push(url.pathname);
        jess.chats = { a: one };
        return Response.json({ change_set_id: "u", summary: "Not sent", value: null });
      },
    },
  );
  const { router } = renderAt("/chats?open=a");
  // The app's first render, the slow part, is over before the wait for the chat starts
  await act(() => router.load());
  return { jess, undone, one };
}

it("undoes a yes given in the chat while it waits, and the card is back", async () => {
  const { jess, undone, one } = await approving(() => {
    const card = { ...MOVING, state: "answered" as const };
    jess.chats = { a: { ...one, approvals: [card] } };
    const value = { card, summary: "Sending it", held_s: 10 };
    return Response.json({ change_set_id: "cs", summary: "Sending it", value });
  });
  const region = await screen.findByRole("region", { name: /Send this email/ });
  expect(within(region).getByRole("checkbox")).not.toBeChecked();
  fireEvent.click(within(region).getByRole("button", { name: "Send it" }));
  expect(await screen.findByText(/in \d+ s$/)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: /Send this email/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(await screen.findByRole("region", { name: /Send this email/ })).toBeInTheDocument();
  expect(undone).toEqual(["/api/activity/cs/undo"]);
});

it.each([
  ["changed", { version: 2 }, /changed before your answer reached me/, true],
  ["expired", { version: 2, state: "expired" as const }, /expired before your answer/, false],
])("shows in the chat an approval that %s before the yes", async (reason, now, words, asks) => {
  const current = { ...MOVING, ...now };
  const { jess, one } = await approving(() => {
    jess.chats = { a: { ...one, approvals: [current] } };
    return Response.json({ error: "stale_decision", detail: "", reason, current }, { status: 409 });
  });
  fireEvent.click(await screen.findByRole("button", { name: "Send it" }));
  expect(await screen.findByText(words)).toBeInTheDocument();
  if (asks) {
    expect(await screen.findByRole("button", { name: "Send it" })).toBeInTheDocument();
    return;
  }
  expect(screen.queryByRole("button", { name: "Send it" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByText(words)).toBeNull();
});
