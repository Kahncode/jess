// The chat of another agent of yours (daily-4-chats.js, Another agent): what it says is never shown as yours.

import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, theirs, you } from "@/test/fake-chats";
import { inboxTests, QUOTE } from "@/test/inbox";

inboxTests();

const TELL = "Done. Tell them the new files are online.";
const AGENT = { key_id: "k1", name: "Claude Code", removed: false };

const asking = (agent: string | null): Schemas["DecisionView"] => ({
  ...QUOTE,
  kind: "effects.approve",
  beside: {
    kind: "effect",
    action: "tests.send",
    asked: { chat_id: "a", title: "Claude Code", text: TELL, at: "2026-12-17T09:00:00Z", agent },
  } as never,
});

function open(agent: Schemas["ChatOf"], asked: string | null) {
  const messages = [theirs("m1", TELL), you("m2", "Wait for Monday")];
  const one = chat("a", { title: agent.name, agent, messages, approvals: [asking(asked)] });
  fakeChats({ chats: { a: one } });
  renderAt("/chats?open=a");
}

it("puts its words under its name, apart from yours, and its card names it", async () => {
  open(AGENT, AGENT.name);
  const its = (await screen.findByText(TELL)).closest("[data-from]");
  expect(its).toHaveAttribute("data-from", "agent");
  expect(its).toHaveTextContent(`Claude Code${TELL}`);
  const yours = screen.getByText("Wait for Monday").closest("[data-from]");
  expect(yours).toHaveAttribute("data-from", "you");
  expect(yours).not.toHaveTextContent("Claude Code");
  expect(screen.getByText(/never counts as yours/)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "What it may do" })).toHaveAttribute(
    "href",
    "/settings/connections?open=k1",
  );
  const card = within(screen.getByRole("region", { name: /Send this email/ }));
  expect(card.getByText("Claude Code asked for this. No answer means no.")).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Reply" })).toBeEnabled();
});

it("names nobody on the card of what you asked there, nor links a key that is gone", async () => {
  open({ ...AGENT, removed: true }, null);
  await screen.findByText(TELL);
  expect(screen.queryByText(/asked for this/)).toBeNull();
  expect(screen.queryByRole("link", { name: "What it may do" })).toBeNull();
});
