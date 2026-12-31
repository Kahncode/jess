// An Inbox card talked about in a chat: opened from the Inbox, answered on either side, and the next one after it.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { chat, fakeChats, said, you } from "@/test/fake-chats";
import { FakeEventSource } from "@/test/fakes";
import { DENTIST, inboxTests, LISBON, press, QUOTE, tap } from "@/test/inbox";

type Card = Schemas["DecisionView"];

inboxTests();

const answered = (card: Card, answer: Card["answer"]): Card => ({
  ...card,
  state: "answered",
  answer,
  answered_at: "2026-12-17T12:00:00Z",
});

/** Jess with these cards in its Inbox, and a chat about the first: an answer brings the next one, as Jess does. */
function talking(
  cards: Card[],
  more: Partial<Schemas["ChatView"]> = {},
  /** What a card is after an answer that came too late: still open. */
  late: Record<string, Card> = {},
) {
  const now = [...cards];
  const opened: string[] = [];
  let through = 1;
  const isOpen = ({ state }: Card) => state === "open";
  const jess = fakeChats(
    {},
    {
      "GET /api/decisions": () =>
        Response.json({ today: [], this_week: now.filter(isOpen), no_rush: [] }),
      "GET /api/decisions/*": () => Response.json({ error: "not_found" }, { status: 404 }),
      "GET /api/notifications": () => Response.json([]),
      "POST /api/decisions/*/chat": (url) => {
        opened.push(url.pathname.split("/")[3] ?? "");
        return Response.json({ chat_id: "a" });
      },
      "POST /api/decisions/*/answer": (url, { body }) => {
        const id = url.pathname.split("/")[3] ?? "";
        const again = late[id];
        if (again) {
          now.splice(at(id), 1, again);
          show();
          const value = { card: again, summary: "Too late", held_s: 0, chat_id: null };
          return Response.json({ change_set_id: null, summary: "Too late", value });
        }
        const card = close(id, (body as { answer: Card["answer"] }).answer);
        const value = { card, summary: "Answered", held_s: 0, chat_id: null };
        return Response.json({ change_set_id: id, summary: "Answered", value });
      },
      "POST /api/activity/*/undo": (url) => {
        const id = url.pathname.split("/")[3] ?? "";
        now.splice(at(id), 1, cards[at(id)] ?? DENTIST);
        show();
        return Response.json({ change_set_id: "u", summary: "Undone", value: null });
      },
    },
  );
  const at = (id: string) => now.findIndex((card) => card.id === id);
  /** The chat as Jess gives it: those closed, then the first open one. */
  const show = () => {
    const here = now.slice(0, through);
    const cards = [...here.filter((card) => !isOpen(card)), ...here.filter(isOpen).slice(0, 1)];
    jess.chats = { a: chat("a", { ...more, cards }) };
  };
  const close = (id: string, answer: Card["answer"]) => {
    const card = answered(now[at(id)] ?? DENTIST, answer);
    now.splice(at(id), 1, card);
    if (!now.slice(0, through).some(isOpen)) through += 1;
    show();
    return card;
  };
  show();
  return { jess, opened, close };
}

const dentist = () => screen.findByRole("region", { name: "Which time for the dentist?" });
const beside = () => screen.getByRole("complementary", { name: "In your Inbox" });

it.each([
  [
    "its button",
    () => {
      tap(/^Talk about it/);
    },
  ],
  [
    "its key",
    () => {
      press("c");
    },
  ],
])("opens the chat of a card by %s, with the card in it", async (_, open) => {
  const { jess, opened } = talking([QUOTE, DENTIST]);
  const { router } = renderAt("/inbox");
  await screen.findByRole("button", { name: /^Talk about it/ });
  open();
  await waitFor(() => {
    expect(router.state.location.href).toBe("/chats?open=a");
  });
  expect(opened).toEqual(["quote"]);
  expect(await screen.findByRole("region", { name: /Send this email/ })).toBeInTheDocument();
  expect(jess.writes).toEqual([]);
  expect(within(beside()).getByText("Now")).toBeInTheDocument();
  expect(within(beside()).getByText("Next")).toBeInTheDocument();
});

it("keeps the card while you talk about it, then brings the next one, and undo the last back", async () => {
  const messages = [you("m1", "Is Thursday free?"), said("m2", "All of it.")];
  talking([DENTIST, LISBON], { messages });
  renderAt("/chats?open=a");
  const card = await dentist();
  expect(screen.getByText("All of it.")).toBeInTheDocument();

  fireEvent.click(within(card).getByRole("button", { name: /^Thursday/ }));
  expect(await screen.findByText(/^You answered “Thursday”: Which time for the/)).toBeVisible();
  expect(screen.getByText("Next in your Inbox: Which time zone in Lisbon?")).toBeInTheDocument();
  expect(within(beside()).getByText("Answered")).toBeInTheDocument();

  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  expect(await dentist()).toBeInTheDocument();
  expect(screen.queryByText(/^You answered/)).toBeNull();
});

it("keeps a card whose answer came too late, with what it asks now", async () => {
  const title = "Which other time for the dentist?";
  const again = {
    ...DENTIST,
    version: DENTIST.version + 1,
    payload: { ...DENTIST.payload, title },
  };
  talking([DENTIST], {}, { dentist: again });
  renderAt("/chats?open=a");
  fireEvent.click(within(await dentist()).getByRole("button", { name: /^Thursday/ }));
  expect(await screen.findByText("Too late")).toBeInTheDocument();
  expect(await screen.findByRole("region", { name: title })).toBeInTheDocument();
});

it("shows a card answered elsewhere as it happens, and the end of the Inbox", async () => {
  const { close } = talking([DENTIST]);
  renderAt("/chats?open=a");
  await dentist();
  // The Inbox is read too
  await screen.findAllByLabelText(/^1 waiting/);
  close("dentist", { template: "choose", option: "tue" });
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
  });
  expect(await screen.findByText(/^You answered “Tuesday”/)).toBeInTheDocument();
  expect(await screen.findByText("Nothing else waits in your Inbox.")).toBeInTheDocument();
});

it("never lets a fast second tap approve what comes after a question", async () => {
  const { jess } = talking([DENTIST, QUOTE]);
  renderAt("/chats?open=a");
  const thursday = within(await dentist()).getByRole("button", { name: /^Thursday/ });
  fireEvent.click(thursday);
  fireEvent.click(thursday);
  const send = await screen.findByRole("button", { name: "Send it" });
  fireEvent.click(send);
  expect(document.querySelector("[data-answering]")).toBeNull();
  expect(jess.chats.a?.cards.at(-1)?.state).toBe("open");

  vi.setSystemTime(Date.now() + 1000);
  fireEvent.click(send);
  expect(await screen.findByText(/^You said yes: Send this email/)).toBeInTheDocument();
});
