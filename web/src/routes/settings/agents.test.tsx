import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { agentAnswers, agentKey, type FakeAgents } from "@/test/fake-agents";
import { fakeConnections } from "@/test/fake-connections";
import { fakeSettings, space } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

const SECRET = "jess_example_secret";

beforeEach(() => {
  fakeEventSource();
  sessionStorage.clear();
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function open(address: string, keys = [agentKey("a", "Codex")]) {
  const fake: FakeAgents = { keys, secrets: [SECRET], writes: [] };
  const spaces = [space("w", "Work"), space("p", "Personal")];
  fakeSettings({ spaces }, fakeConnections(), agentAnswers(fake));
  return { fake, ...renderAt(`/settings/connections${address}`) };
}

const tap = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
const list = () => within(screen.getByRole("region", { name: "Your other agents" }));

/** The secret is nowhere but on the page: not in the address, what was read, or what the device keeps. */
function expectNotKept({ router, queryClient }: ReturnType<typeof open>) {
  const read = queryClient.getQueryCache().getAll();
  const kept = [
    router.state.location.href,
    read.map((query) => query.state.data),
    Object.entries(sessionStorage),
    Object.entries(localStorage),
  ];
  expect(JSON.stringify(kept)).not.toContain(SECRET);
}

it("lets another agent in: its key is shown once, then it is in the list", async () => {
  const app = open("");
  await screen.findByRole("region", { name: "Your other agents" });
  tap("Let another agent in");
  fireEvent.change(await screen.findByLabelText("Its name"), { target: { value: "Claude Code" } });
  fireEvent.click(screen.getByRole("switch", { name: "Update" }));

  tap("Make its key");
  expect(await screen.findByRole("alert")).toHaveTextContent("space");
  expect(app.fake.writes).toEqual([]);
  tap("Work");
  tap("Make its key");

  const config = (await screen.findByText(new RegExp(SECRET))).textContent;
  expect(JSON.parse(config)).toEqual({
    mcpServers: {
      jess: {
        type: "http",
        url: "https://jess.example.ts.net/mcp",
        headers: { Authorization: `Bearer ${SECRET}` },
      },
    },
  });
  expect(app.fake.writes).toEqual([
    [
      "POST /api/agents",
      {
        name: "Claude Code",
        can_read: true,
        can_add: true,
        can_update: false,
        can_talk: false,
        trusted: false,
        space_ids: ["w"],
        ends_on: null,
        most_a_month: null,
      },
    ],
  ]);
  expectNotKept(app);

  tap("Done");
  expect(await screen.findByRole("heading", { name: "Claude Code" })).toBeInTheDocument();
  expect(list().getByRole("button", { name: /^Claude Code/ })).toHaveAttribute("aria-current");
  expect(document.documentElement.outerHTML).not.toContain(SECRET);
});

it("gives a new key once confirmed, and forgets it when you open something else", async () => {
  const app = open("?open=a");
  fireEvent.click(await screen.findByRole("button", { name: "New key" }));
  expect(app.fake.writes).toEqual([]);
  tap("Make a new key");
  await screen.findByText(new RegExp(SECRET));
  expectNotKept(app);

  tap("Let another agent in");
  await screen.findByLabelText("Its name");
  fireEvent.click(list().getByRole("button", { name: /^Codex/ }));
  await screen.findByRole("button", { name: "New key" });
  expect(document.documentElement.outerHTML).not.toContain(SECRET);
});

it("saves each change at once, never without a space, and a day only once it is given", async () => {
  const { fake } = open("?open=a");
  await screen.findByRole("button", { name: "Work" });
  tap("Work");
  expect(await screen.findByRole("alert")).toHaveTextContent("at least one space");
  tap("Personal");
  tap("A day");
  const day = screen.getByLabelText("Its last day");
  fireEvent.change(day, { target: { value: "2100-01-31" } });
  await waitFor(() => {
    expect(fake.writes).toHaveLength(1);
  });
  fireEvent.blur(day);
  await waitFor(() => {
    expect(fake.keys[0]?.ends_on).toBe("2100-01-31");
  });
  tap("Never");

  await waitFor(() => {
    expect(fake.writes).toEqual([
      ["PATCH /api/agents/a", { space_ids: ["w", "p"] }],
      ["PATCH /api/agents/a", { ends_on: "2100-01-31" }],
      ["PATCH /api/agents/a", { ends_on: null }],
    ]);
  });
});

it("lets one talk to Jess only while it may read, for so much a month, and opens its chat", async () => {
  const lately = [
    { summary: "Asked “What did they decide?”", chat_id: "c1" },
    { summary: 'Added "Renew the certificate"', chat_id: null },
  ].map((did, i) => ({
    ...did,
    id: `d${String(i)}`,
    created_at: "2026-12-02T08:00:00Z",
    waiting: false,
  }));
  const { fake } = open("?open=a", [agentKey("a", "Codex", { lately })]);
  const talk = () => screen.queryByRole("switch", { name: "Talk to me" });
  expect(await screen.findByRole("switch", { name: "Talk to me" })).not.toBeChecked();
  expect(screen.getByRole("link", { name: "Open the chat" })).toHaveAttribute(
    "href",
    "/chats?open=c1",
  );
  fireEvent.click(screen.getByRole("switch", { name: "Talk to me" }));
  await waitFor(() => {
    expect(fake.keys[0]?.can_talk).toBe(true);
  });
  fireEvent.click(screen.getByRole("switch", { name: "Read" }));
  expect(talk()).toBeNull();
  const most = screen.getByLabelText("Most a month, in dollars");
  fireEvent.change(most, { target: { value: "lots" } });
  fireEvent.blur(most);
  expect(await screen.findByRole("alert")).toHaveTextContent("amount in dollars");
  fireEvent.change(most, { target: { value: "2,50" } });
  fireEvent.blur(most);

  await waitFor(() => {
    expect(fake.writes).toEqual([
      ["PATCH /api/agents/a", { can_talk: true }],
      ["PATCH /api/agents/a", { can_read: false, can_talk: false }],
      ["PATCH /api/agents/a", { most_a_month: 2.5 }],
    ]);
  });
});

it("removes one only once confirmed, and says which have ended", async () => {
  const { fake } = open("?open=a", [
    agentKey("a", "Codex"),
    agentKey("b", "Old one", { ended: true, last_used_at: "2026-12-02T08:00:00Z" }),
  ]);
  fireEvent.click(await screen.findByRole("button", { name: "Remove" }));
  expect(fake.writes).toEqual([]);
  const dialog = within(screen.getByRole("dialog", { name: "Remove Codex?" }));
  fireEvent.click(dialog.getByRole("button", { name: "Remove" }));

  await waitFor(() => {
    expect(
      list()
        .getAllByRole("button")
        .map((row) => row.textContent),
    ).toEqual(["Old oneEnded", "Let another agent in"]);
  });
  expect(fake.writes).toEqual([["DELETE /api/agents/a", undefined]]);
});
