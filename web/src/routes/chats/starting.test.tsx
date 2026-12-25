// Where a chat starts outside Chats: the Jess bar, on what is on screen, and a setup guide's help.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { MAPS_SETUP } from "@/routes/settings/connections-data";
import { renderAt } from "@/test/app";
import { fakeChats } from "@/test/fake-chats";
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

it("starts a chat from the Jess bar, about the project on screen", async () => {
  const project = item("p1", { title: "Ski week", preset: "project" });
  const around = { place: null, parent: null, children: [], links: [], waits: [], log: [] };
  const repeat = new FakeTimes().repeatOf("p1");
  const jess = fakeChats(
    {},
    { "GET /api/items/*": () => Response.json({ ...project, ...around, repeat }) },
  );
  const { router } = renderAt("/projects/p1");
  await screen.findByRole("heading", { name: "Ski week", level: 1 });
  ask(screen.getByRole("textbox", { name: "Ask Jess" }), "What is left?");
  await screen.findByRole("textbox", { name: "Reply" });
  expect(router.state.location.href).toBe("/chats?open=started");
  // From here on, the bar is about nothing on screen
  ask(screen.getByRole("textbox", { name: "Ask Jess" }), "And the weather?");
  await waitFor(() => {
    expect(jess.writes.map(([, body]) => (body as Schemas["NewChat"]).item_ids)).toEqual([
      ["p1"],
      [],
    ]);
  });
});

const KEYS = {
  "GET /api/vault": () => Response.json({ state: "open" }),
  "GET /api/secrets": () => Response.json([]),
  "GET /api/connections": () => Response.json([]),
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
  await waitFor(() => {
    expect(jess.writes.map(([path]) => path)).toEqual([
      "POST /api/chats",
      "PATCH /api/chats/started",
      "POST /api/chats/started/messages",
    ]);
  });
  const told = (jess.writes[1]?.[1] as { guide: Schemas["GuideContext"] }).guide;
  expect(told.last_test).toContain("Routes is off");
  // The step that fixes it
  expect(told.step).toBe(1);
  expect(JSON.stringify(jess.writes)).not.toContain("maps-typed-7c2e");
});

it("offers no help before a model is set", async () => {
  fakeChats({ choices: { main: null, cheap: null, roles: [] } }, KEYS);
  renderAt(MAPS_SETUP);
  await screen.findByRole("button", { name: "Check the key" });
  await screen.findByRole("textbox", { name: "Ask Jess" });
  expect(screen.queryByRole("button", { name: "Help me with this" })).toBeNull();
});
