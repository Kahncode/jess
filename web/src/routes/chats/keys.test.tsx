// Keys pasted in a chat (features §18b, D96): to the vault through the secure field alone, or held back.

import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, type FakeChats, you } from "@/test/fake-chats";
import { type Answer, fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function open(one: Schemas["ChatView"], held: Partial<FakeChats>, more?: Record<string, Answer>) {
  const jess = fakeChats({ chats: { [one.id]: one }, ...held }, more);
  return { jess, ...renderAt(`/chats?open=${one.id}`) };
}

const reply = () => screen.findByRole("textbox", { name: "Reply" });
const type = (field: HTMLElement, value: string) => {
  fireEvent.change(field, { target: { value } });
};

const KEY = "tvly-invented-5f1e";

it("gives one it caught to the vault through the secure field alone", async () => {
  const text = `Here is the key 🔑 ${KEY}`;
  const start = Array.from(text).length - KEY.length;
  const sent = {
    chat_id: "a",
    message_id: "m1",
    run_id: "r1",
    waits: false,
    keys: [{ name: "Tavily", start, end: start + KEY.length }],
  };
  const typed: unknown[] = [];
  const { jess, queryClient } = open(
    chat("a", { messages: [you("m1", "Here is the key 🔑 [key removed]")] }),
    { sending: [Response.json(sent)] },
    {
      "POST /api/secrets/fields": (_, { body }) => {
        jess.writes.push(["field", body]);
        return Response.json({ path: "/api/secure-fields/once", seconds: 600 });
      },
      "POST /api/secure-fields/once": (_, { body }) => {
        typed.push(body);
        return Response.json({});
      },
    },
  );
  const field = await reply();
  type(field, text);
  fireEvent.submit(field);
  expect(await screen.findByText("[key removed]")).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "Save the key to the vault" }));
  type(screen.getByRole("textbox", { name: "What it is for" }), "Web search");
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(screen.queryByText("That looks like a key")).toBeNull();
  });
  expect(typed).toEqual([KEY]);
  expect(JSON.stringify(jess.writes.slice(1))).not.toContain(KEY);
  expect(
    JSON.stringify(
      queryClient
        .getQueryCache()
        .getAll()
        .map((q) => q.state.data),
    ),
  ).not.toContain(KEY);
});

it("holds back what only may be one, until you send it anyway", async () => {
  const held = Response.json({ error: "might_be_a_key" }, { status: 409 });
  const { jess } = open(chat("a"), { sending: [held] });
  const field = await reply();
  type(field, "The order is 8f3kQz71LmXv09aPtR");
  fireEvent.submit(field);
  fireEvent.click(await screen.findByRole("button", { name: "Edit the message" }));
  expect(field).toHaveValue("The order is 8f3kQz71LmXv09aPtR");
  jess.sending.push(Response.json({ error: "might_be_a_key" }, { status: 409 }));
  fireEvent.submit(field);
  fireEvent.click(await screen.findByRole("button", { name: "Send anyway" }));
  await waitFor(() => {
    expect(screen.queryByText("Is this a key?")).toBeNull();
  });
  expect(jess.writes.map(([, body]) => (body as Schemas["NewMessage"]).send_anyway)).toEqual([
    false,
    false,
    true,
  ]);
});
