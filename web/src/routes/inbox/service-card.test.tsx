import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const choose = (title: string, first: [string, string]) => ({
  template: "choose" as const,
  title,
  line: "Nothing is connected until you say so.",
  options: [first, ["later", "Not now"] as const].map(([key, label]) => ({
    key,
    label,
    suggested: false,
  })),
});

it.each([
  [
    "what I found",
    card("a", choose("Connect Ledger?", ["see", "See what I found"]), {
      kind: "mcp.found",
      beside: { kind: "found_connection", found_id: "f", chat_id: null },
    }),
    "See what I found",
    { found: "f" },
  ],
  [
    "a service that changed",
    card("a", choose("Ledger changed", ["open", "See what changed"]), {
      kind: "mcp.changed",
      beside: {
        kind: "server",
        server_id: "s",
        name: "Ledger",
        problem: null,
        since: null,
        waiting: ["look"],
      },
    }),
    "See what changed",
    { open: "s" },
  ],
])("opens %s in Connections, which answers nothing", async (_, about, label, search) => {
  const jess = fakeJess([about]);
  const { router } = renderAt("/inbox");
  await screen.findByText("Not now");
  tap(new RegExp(label));
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/settings/connections");
  });
  expect(router.state.location.search).toEqual(search);
  expect(jess.state.posted).toEqual([]);
});
