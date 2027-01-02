// Where a chat starts outside Chats: the Jess bar, on what is on screen, and a setup guide's help.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { MAPS_SETUP } from "@/routes/settings/connections-data";
import { renderAt } from "@/test/app";
import { chat, fakeChats, type FakeChats, you } from "@/test/fake-chats";
import {
  CLIENT_ID,
  connection,
  connectionAnswers,
  type FakeConnections,
  fakeConnections,
  unfinished,
} from "@/test/fake-connections";
import { space } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";
import { FakeTimes } from "@/test/fake-times";
import { item } from "@/test/items";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const ask = (field: HTMLElement, text: string) => {
  fireEvent.change(field, { target: { value: text } });
  fireEvent.submit(field);
};

/** The project "Ski week" on screen. */
async function openProject() {
  const project: Schemas["ItemDetail"] = {
    ...item("p1", { title: "Ski week", preset: "project" }),
    place: null,
    people: [],
    parent: null,
    children: [],
    links: [],
    waits_above: [],
    planned_min: null,
    wait: null,
    waits: [],
    log: [],
    repeat: new FakeTimes().repeatOf("p1"),
  };
  const jess = fakeChats({}, { "GET /api/items/*": () => Response.json(project) });
  const { router } = renderAt("/projects/p1");
  // The app's first render, the slow part, is over before the wait for the page's own data starts
  await act(() => router.load());
  await screen.findByRole("heading", { name: "Ski week", level: 1 });
  return { jess, router };
}

const about = ({ writes }: FakeChats) =>
  writes.map(([, body]) => (body as Schemas["NewChat"]).item_ids);

it("starts a chat from the Jess bar, about the project on screen", async () => {
  const { jess, router } = await openProject();
  ask(screen.getByRole("textbox", { name: "Ask Jess" }), "What is left?");
  await screen.findByRole("textbox", { name: "Reply" });
  expect(router.state.location.href).toBe("/chats?open=started");
  // From here on, the bar is about nothing on screen
  ask(screen.getByRole("textbox", { name: "Ask Jess" }), "And the weather?");
  await waitFor(() => {
    expect(about(jess)).toEqual([["p1"], []]);
  });
});

it("keeps what a message held back was about, once edited", async () => {
  const { jess } = await openProject();
  jess.sending.push(Response.json({ error: "might_be_a_key" }, { status: 409 }));
  ask(screen.getByRole("textbox", { name: "Ask Jess" }), "Order 8f3kQz71LmXv09aPtR?");
  fireEvent.click(await screen.findByRole("button", { name: "Edit the message" }));
  ask(screen.getByRole("textbox", { name: "Message Jess" }), "Where is the order?");
  await screen.findByRole("textbox", { name: "Reply" });
  expect(about(jess)).toEqual([["p1"], ["p1"]]);
});

const KEYS = {
  "GET /api/vault": () => Response.json({ state: "open" }),
  "GET /api/secrets": () => Response.json([]),
  "GET /api/agents": () => Response.json([]),
  "GET /api/connections": () => Response.json([]),
  "GET /api/mcp/servers": () => Response.json([]),
  "POST /api/places/maps-key/fields": () =>
    Response.json({ path: "/api/secure-fields/once", seconds: 600 }),
  "POST /api/secure-fields/once": () => {
    const test = { places: null, routes: "routes_off", project: "42" };
    return Response.json({ error: "maps_key_refused", test }, { status: 422 });
  },
};

it("helps with a setup guide, knowing the step and what its last test found", async () => {
  const jess = fakeChats({}, KEYS);
  renderAt(MAPS_SETUP);
  fireEvent.click(await screen.findByRole("button", { name: "Help me with this" }));
  const help = screen.getByRole("region", { name: "Help with this" });
  const field = () => within(help).getByRole("textbox", { name: "What do you see?" });
  fireEvent.focus(screen.getByLabelText("Key"));
  ask(field(), "Where is this page?");
  await waitFor(() => {
    expect(jess.writes).toHaveLength(1);
  });
  const { guide } = jess.writes[0]?.[1] as Schemas["NewChat"];
  expect(guide).toMatchObject({ step: 2, last_test: null });
  expect(guide?.steps.length).toBeGreaterThan(1);

  // A test that fails tells the chat, before the next message
  fireEvent.change(screen.getByLabelText("Key"), { target: { value: "maps-typed-7c2e" } });
  fireEvent.click(screen.getByRole("button", { name: "Check the key" }));
  await screen.findByRole("heading", { name: "Something is missing" });
  ask(field(), "It failed");
  // Until the chat is told, what you type next is neither sent nor lost
  expect(field()).toHaveValue("");
  ask(field(), "And now?");
  await waitFor(() => {
    expect(jess.writes.map(([path]) => path)).toEqual([
      "POST /api/chats",
      "PATCH /api/chats/started",
      "POST /api/chats/started/messages",
    ]);
  });
  expect(jess.writes[2]?.[1]).toMatchObject({ text: "It failed" });
  expect(field()).toHaveValue("And now?");
  const told = (jess.writes[1]?.[1] as { guide: Schemas["GuideContext"] }).guide;
  expect(told.last_test).toContain("Routes is off");
  // The step that fixes it
  expect(told.step).toBe(1);
  expect(JSON.stringify(jess.writes)).not.toContain("maps-typed-7c2e");
});

it("sends a pasted screenshot to the chat of the guide, and keeps it when it couldn't go", async () => {
  const jess = fakeChats({}, KEYS);
  renderAt(MAPS_SETUP);
  fireEvent.click(await screen.findByRole("button", { name: "Help me with this" }));
  const help = within(screen.getByRole("region", { name: "Help with this" }));
  const field = help.getByRole("textbox", { name: "What do you see?" });
  const paste = (file: File) =>
    fireEvent.paste(field, { clipboardData: { files: [file], getData: () => "" } });
  // No model reads an iPhone's own format
  for (const type of ["application/pdf", "image/heic"]) {
    paste(new File(["no"], "page", { type }));
    expect(help.getByText(/I can only take pictures/)).toBeVisible();
    expect(help.queryByText("page")).toBeNull();
  }
  paste(new File(["seen"], "page.png", { type: "image/png" }));
  expect(help.getByText("page.png")).toBeVisible();

  jess.sending.push(Response.json({ error: "no_vision" }, { status: 409 }));
  fireEvent.click(help.getByRole("button", { name: "Send" }));
  expect(await screen.findByText(/can't see pictures/)).toBeVisible();
  expect(help.getByText("page.png")).toBeVisible();

  jess.chats.started = chat("started", {
    messages: [you("m", "", { pictures: [{ id: "p", media_type: "image/png" }] })],
  });
  fireEvent.click(help.getByRole("button", { name: "Send" }));
  expect(await help.findByRole("img", { name: "What you sent" })).toHaveAttribute(
    "src",
    "/api/chats/started/pictures/p",
  );
  expect(help.queryByText("page.png")).toBeNull();
  expect(jess.writes[1]).toEqual([
    "POST /api/chats",
    expect.objectContaining({
      text: "This is what I see.",
      guide: expect.objectContaining({ step: 1 }) as unknown,
      pictures: [{ media_type: "image/png", content: btoa("seen") }],
    }),
  ]);
});

const CONTACTS_OFF = {
  problem: null,
  contacts: { problem: "api_switched_off", api: "contacts", project: "123456789012" } as const,
  mail: null,
};

it.each<[string, string, Partial<FakeConnections>, number, string]>([
  [
    "why the sign-in failed",
    "/settings/connections?sign_in=client_refused&connection=a",
    { connections: [unfinished("a", CLIENT_ID)] },
    2,
    "Google doesn't accept these two codes",
  ],
  [
    "what the test found",
    "/setup/calendar?connected=a",
    { connections: [connection("a")], test: CONTACTS_OFF },
    3,
    "Contacts are off in your Google app",
  ],
])("helps to connect Google, knowing %s", async (_, address, google, step, found) => {
  const progress = { finished_at: null, marks: {} };
  const jess = fakeChats(
    {},
    {
      ...connectionAnswers(fakeConnections(google)),
      "GET /api/spaces": () => Response.json([space("p", "Personal")]),
      "GET /api/onboarding": () => Response.json(progress),
      "GET /api/secrets": () => Response.json([]),
    },
  );
  const { router } = renderAt(address);
  await screen.findByText(new RegExp(found));
  const { pathname } = router.state.location;
  fireEvent.click(await screen.findByRole("button", { name: "Help me with this" }));
  ask(screen.getByRole("textbox", { name: "What do you see?" }), "What now?");
  const started = () => jess.writes.find(([path]) => path === "POST /api/chats")?.[1];
  await waitFor(() => {
    expect(started()).toMatchObject({
      guide: { id: "google-personal", step, last_test: expect.stringContaining(found) as string },
    });
  });
  // Asking is not going on to the next step
  expect(router.state.location.pathname).toBe(pathname);
});

it("offers no help before a model is set", async () => {
  fakeChats({ choices: { main: [], cheap: [], roles: [] } }, KEYS);
  renderAt(MAPS_SETUP);
  await screen.findByRole("button", { name: "Check the key" });
  await screen.findByRole("textbox", { name: "Ask Jess" });
  expect(screen.queryByRole("button", { name: "Help me with this" })).toBeNull();
});
