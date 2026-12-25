// Chats, in each state of its mockup (daily-4-chats.js), and what is written in them.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, type FakeChats, listed, said, work, you } from "@/test/fake-chats";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";
import type { Answer } from "@/test/fakes";
import { DENTIST, QUOTE } from "@/test/inbox";

// Thursday 17/12/26, 10:00
const NOW = new Date("2026-12-17T10:00:00Z");

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function open(
  one: Schemas["ChatView"],
  held: Partial<FakeChats> = {},
  more?: Record<string, Answer>,
) {
  const jess = fakeChats({ chats: { [one.id]: one }, ...held }, more);
  return { jess, ...renderAt(`/chats?open=${one.id}`) };
}

const reply = () => screen.findByRole("textbox", { name: "Reply" });
const type = (field: HTMLElement, value: string) => {
  fireEvent.change(field, { target: { value } });
};
const press = (name: string | RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
/** The button of the chat's own field: the Jess bar has one too. */
const sendOrStop = (field: HTMLElement) =>
  within(field.closest("form") ?? field).getByRole("button");
const runStream = () => {
  const stream = FakeEventSource.opened.findLast(({ url }) => url.startsWith("/api/runs/"));
  if (!stream) throw new Error("No reply is followed");
  return stream;
};
const paths = ({ writes }: FakeChats) => writes.map(([path]) => path);

describe("the list", () => {
  it("says what each chat waits for, today's first, and moves by key", async () => {
    fakeChats({
      chats: { a: chat("a"), b: chat("b") },
      list: [
        listed("a", "The dentist", { state: "question", gist: "Which **time**?" }),
        listed("b", "The banker", { updated_at: "2026-12-14T09:00:00Z" }),
      ],
    });
    const { router } = renderAt("/chats");
    const row = await screen.findByRole("button", { name: /^The dentist/ });
    expect(row).toHaveTextContent("Needs an answer");
    expect(row).toHaveTextContent("Which time?");
    expect(screen.getByRole("heading", { name: "What do you need?" })).toBeInTheDocument();
    const rows = [...document.querySelectorAll("[data-chat]")].map((each) => each.textContent);
    expect(rows.map((text) => text.slice(0, 9))).toEqual(["The denti", "The banke"]);
    expect(screen.getByText("Earlier").nextElementSibling).toHaveTextContent("The banker");
    fireEvent.keyDown(document.body, { key: "j", code: "KeyJ" });
    await waitFor(() => {
      expect(router.state.location.search).toEqual({ open: "a" });
    });
  });

  it("starts a chat from its own field", async () => {
    const jess = fakeChats();
    const { router } = renderAt("/chats?open=new");
    const field = await screen.findByRole("textbox", { name: "Message Jess" });
    type(field, "Plan my week");
    fireEvent.submit(field);
    await reply();
    expect(router.state.location.search).toEqual({ open: "started" });
    expect(paths(jess)).toEqual(["POST /api/chats"]);
  });
});

describe("a reply", () => {
  it("shows as it is written, then as it ended, also after a reload", async () => {
    const asked = you("m1", "Replan Thursday");
    const { jess, queryClient, unmount } = open(chat("a", { messages: [asked], replying: "r1" }));
    await screen.findByText("Working on it");
    act(() => {
      runStream().emit("tool_call", { tool: "plan_replan", status: "running" });
    });
    expect(screen.getByText("Planning your week")).toBeInTheDocument();
    act(() => {
      runStream().emit("tokens", { text: "Done for " });
      runStream().emit("tokens", { text: "the morning." });
    });
    expect(screen.getByText("Done for the morning.")).toBeInTheDocument();
    unmount();
    queryClient.clear();

    // Opened again halfway: the stream starts over from the reply's first word
    renderAt("/chats?open=a");
    await screen.findByText("Working on it");
    act(() => {
      runStream().emit("tokens", { text: "Done for the morning." });
    });
    expect(screen.getByText("Done for the morning.")).toBeInTheDocument();
    const whole = said("m2", "Done for the morning. Friday is free.");
    jess.chats.a = chat("a", { messages: [asked, whole] });
    act(() => {
      runStream().emit("end");
    });
    expect(await screen.findByText("Done for the morning. Friday is free.")).toBeInTheDocument();
    expect(runStream().readyState).toBe(FakeEventSource.CLOSED);
    expect(sendOrStop(await reply())).toHaveAccessibleName("Send");
  });

  it("is steered by Enter while it is written, and stopped by the empty field's button", async () => {
    const messages = [you("m1", "Replan Thursday"), you("m2", "Keep Friday free", { waits: true })];
    const { jess } = open(chat("a", { messages, replying: "r1" }));
    const field = await reply();
    expect(screen.getByText("Jess reads this after the current step")).toBeInTheDocument();
    press("Remove");
    await waitFor(() => {
      expect(screen.queryByText("Keep Friday free")).toBeNull();
    });
    expect(sendOrStop(field)).toHaveAccessibleName("Stop");
    type(field, "And the quote");
    expect(sendOrStop(field)).toHaveAccessibleName("Send");
    fireEvent.submit(field);
    await waitFor(() => {
      expect(jess.writes.at(-1)).toEqual([
        "POST /api/chats/a/messages",
        expect.objectContaining({ text: "And the quote" }),
      ]);
    });
    expect(field).toHaveValue("");
    // A second press on Send, which has just become Stop
    fireEvent.click(sendOrStop(field));
    expect(paths(jess)).not.toContain("POST /api/runs/r1/stop");
    vi.setSystemTime(NOW.getTime() + 1000);
    fireEvent.click(sendOrStop(field));
    await waitFor(() => {
      expect(paths(jess)).toContain("POST /api/runs/r1/stop");
    });
  });

  it("keeps its work closed, undoes what it changed, and says what became of each task", async () => {
    const tools = [{ tool: "items_search", status: "done" as const, said: 'searched "quote"' }];
    const { jess } = open(
      chat("a", {
        messages: [
          you("m1", "Replan"),
          said("m2", "Moved.", { work: work({ tools, change_set_id: "c9" }) }),
        ],
        changed: [
          {
            item_id: "i1",
            title: "Pricing page",
            kind: "moved",
            was: "2026-12-17T11:00:00Z",
            now: "2026-12-17T14:00:00Z",
          },
        ],
      }),
    );
    const steps = await screen.findByText(/searched "quote"/);
    expect(steps.closest("details")).not.toHaveAttribute("open");
    expect(screen.getByRole("complementary", { name: "The changes" })).toHaveTextContent(
      /Pricing page.*11:00.* to .*2:00/,
    );
    press("Undo");
    await waitFor(() => {
      expect(paths(jess)).toEqual(["POST /api/activity/c9/undo"]);
    });
  });

  it("says that you stopped it", async () => {
    open(chat("a", { messages: [you("m1", "Go"), said("m2", "Half", { ended: "stopped" })] }));
    expect(await screen.findByText("Stopped by you")).toBeInTheDocument();
    expect(screen.getByText("Half")).toBeInTheDocument();
  });
});

describe("cards", () => {
  const answered: Record<string, Answer> = {
    "POST /api/decisions/*/answer": (url, { body }) => {
      answers.push([url.pathname, body]);
      return Response.json({
        change_set_id: null,
        summary: "Answered",
        value: { card: null, summary: "Answered" },
      });
    },
  };
  let answers: [string, unknown][] = [];
  beforeEach(() => {
    answers = [];
  });

  it("asks a question in the conversation", async () => {
    const question = { ...DENTIST, id: "q" };
    open(chat("a", { messages: [you("m1", "Book it")], replying: "r1", question }), {}, answered);
    await screen.findByText("Which time for the dentist?");
    // It waits for you: nothing says it works
    expect(screen.queryByText("Working on it")).toBeNull();
    press(/^Tuesday/);
    await waitFor(() => {
      expect(answers.map(([path]) => path)).toEqual(["/api/decisions/q/answer"]);
    });
  });

  it("raises a limit it went over", async () => {
    const target = { space_id: null, project_id: null, routine: null };
    const over_limit = { target, amount: "20", used: "20.40" };
    const { jess } = open(
      chat("a", { messages: [you("m1", "Go"), said("m2", "Done.", { over_limit })] }),
      {},
      {
        "GET /api/costs/limits": () =>
          Response.json([{ target, name: "Everything", amount: 20, used: 20.4, level: "reached" }]),
        "PUT /api/costs/limits": (_, { body }) => {
          jess.writes.push(["limit", body]);
          return Response.json({ change_set_id: "c", summary: "Raised", value: null });
        },
      },
    );
    const raise = await screen.findByRole("button", { name: /^Raise to .*30/ });
    expect(screen.getByText(/I still answer what you type/)).toBeInTheDocument();
    fireEvent.click(raise);
    await waitFor(() => {
      expect(jess.writes).toEqual([["limit", { target, amount: 30 }]]);
    });
  });
});

describe("keys", () => {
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
    press("Save");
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
});

it("changes the chat's model, with its price", async () => {
  const { jess } = open(chat("a"));
  const picker = await screen.findByRole("combobox", { name: "Model for this chat" });
  expect(picker).toHaveTextContent(/Cedar Small · about .* read, .* written, per million words/);
  fireEvent.change(picker, { target: { value: "cedar/small" } });
  await waitFor(() => {
    expect(jess.writes).toEqual([["PATCH /api/chats/a", { model: "cedar/small" }]]);
  });
});

it("deletes the chat once you say so", async () => {
  const { jess, router } = open(chat("a", { messages: [you("m1", "Hello")] }));
  fireEvent.click(await screen.findByRole("button", { name: "Delete chat" }));
  expect(jess.writes).toEqual([]);
  press("Delete it");
  await waitFor(() => {
    expect(router.state.location.search).toEqual({});
  });
  expect(paths(jess)).toEqual(["DELETE /api/chats/a"]);
});

it("shows, on a phone, the chat or what it makes, without the Jess bar", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: query === "(max-width: 760px)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
  open(chat("a", { messages: [you("m1", "Hello")], approvals: [QUOTE] }));
  await reply();
  expect(screen.queryByRole("textbox", { name: "Ask Jess" })).toBeNull();
  press("For your yes");
  expect(document.querySelector(".chat")).toHaveAttribute("data-side", "panel");
  expect(await screen.findByRole("region", { name: /Send this email/ })).toBeInTheDocument();
  press("Chats");
  expect(await screen.findByRole("textbox", { name: "Ask Jess" })).toBeInTheDocument();
});
