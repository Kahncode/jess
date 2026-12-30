// What I found to connect, in a chat: its card and its panel, and that a key is never asked for there.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, you } from "@/test/fake-chats";
import { card } from "@/test/fake-jess";
import { found, foundView, service } from "@/test/fake-services";
import { inboxTests } from "@/test/inbox";

const leaveFor = vi.hoisted(() => vi.fn());
vi.mock("@/lib/leaving", async (original) => ({ ...(await original<object>()), leaveFor }));

inboxTests();

const CARD = card(
  "c",
  {
    template: "choose",
    title: "Connect Ledger?",
    line: "Nothing is connected until you say so.",
    options: [
      { key: "see", label: "See what I found", suggested: false },
      { key: "later", label: "Not now", suggested: false },
    ],
  },
  { kind: "mcp.found" },
);

function proposing(more: Partial<Schemas["Found"]> = {}) {
  const view = foundView({ found: found(more), chat_id: "a", card: CARD, space_id: "p" });
  const jess = fakeChats(
    { chats: { a: chat("a", { messages: [you("m", "Connect my Ledger")], connections: [view] }) } },
    {
      "GET /api/spaces": () => Response.json([{ id: "p", name: "Personal" }]),
      "GET /api/mcp/found/*": () => Response.json(view),
      "GET /api/mcp/servers": () => Response.json([]),
      "GET /api/connections": () => Response.json([]),
      "GET /api/agents": () => Response.json([]),
      "GET /api/secrets": () => Response.json([]),
      "POST /api/mcp/found/*/connect": (_, { body }) => {
        jess.writes.push(["connect", body]);
        const value = service({ way: "registration", problem: "not_signed_in", tools: [] });
        return Response.json({ change_set_id: null, value });
      },
      "POST /api/mcp/servers/*/sign-in": () => {
        jess.writes.push(["sign-in", undefined]);
        return Response.json({ address: "https://ledger.example/allow", seconds: 600 });
      },
      "POST /api/decisions/*/answer": (_, { body }) => {
        jess.writes.push(["answer", body]);
        const answered = { ...CARD, state: "answered" };
        const value = { card: answered, summary: "Left it", held_s: null };
        return Response.json({ change_set_id: "c1", summary: "Left it", value });
      },
    },
  );
  return { jess, ...renderAt("/chats?open=a") };
}

it("signs in at its own site from the card, once you said yes there", async () => {
  const { jess } = proposing();
  const region = await screen.findByRole("region", { name: "Connect Ledger?" });
  await waitFor(() => {
    expect(region).toHaveTextContent("SpacePersonal");
  });
  expect(screen.getByRole("complementary", { name: "What I found" })).toHaveTextContent(
    "Run byledger.example, the same site",
  );
  expect(jess.writes).toEqual([]);
  fireEvent.click(within(region).getByRole("button", { name: "Sign in at Ledger" }));
  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith("https://ledger.example/allow", null);
  });
  expect(jess.writes).toEqual([
    ["connect", { space_id: "p", only_you_write: false }],
    ["sign-in", undefined],
  ]);
});

it("shows one with a warning, or that needs a key, on its page in Settings", async () => {
  const { router } = proposing({ ways: ["key"], other_domains: ["else.example"] });
  const region = await screen.findByRole("region", { name: "Connect Ledger?" });
  expect(screen.getByText(/leads to else\.example/)).toBeInTheDocument();
  expect(within(region).queryByRole("button", { name: /Sign in/ })).toBeNull();
  expect(screen.queryByLabelText("Ledger key")).toBeNull();
  fireEvent.click(within(region).getByRole("button", { name: "See what I found" }));
  expect(await screen.findByLabelText("Ledger key")).toBeInTheDocument();
  expect(router.state.location.search).toEqual({ found: "f" });
});

it("leaves it with Not now", async () => {
  const { jess } = proposing();
  const region = await screen.findByRole("region", { name: "Connect Ledger?" });
  fireEvent.click(within(region).getByRole("button", { name: "Not now" }));
  await waitFor(() => {
    expect(jess.writes).toMatchObject([
      ["answer", { answer: { template: "choose", option: "later" } }],
    ]);
  });
  expect(screen.queryByRole("region", { name: "Connect Ledger?" })).toBeNull();
});
