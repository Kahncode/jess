// A stand-in for Jess's decision cards in the Inbox's tests: its open cards, the answers it applied, Undo, a refusal to
// set up, and being out of reach.

import { vi } from "vitest";

import type { Schemas } from "@/api/client";
import { type Answer, serve, type Sent } from "@/test/fakes";

type Card = Schemas["DecisionView"];

export function card(id: string, payload: Card["payload"], more: Partial<Card> = {}): Card {
  return {
    id,
    kind: "examples.kind",
    matter_key: `examples:${id}`,
    payload,
    item_id: null,
    decide_by: null,
    expires_at: null,
    state: "open",
    answer: null,
    answered_at: null,
    version: 1,
    created_at: "2026-12-17T08:00:00Z",
    ...more,
  };
}

interface State {
  open: Card[];
  /** The ids of those needed today; the others are for this week. */
  today: string[];
  posted: Posted[];
  undone: string[];
  offline: boolean;
  signedOut: boolean;
  updating: boolean;
  /** While set, a read of the cards is answered once it resolves, with the cards as they were when it was asked. */
  slowRead: Promise<void> | null;
  refuse: Record<string, { reason: string; current: Card }>;
  /** The chat each card's answer opens. */
  chats: Record<string, string>;
  /** Cards whose answers come too late: they stay open, as they are given here, and Jess says this. */
  late: Record<string, { current: Card; summary: string }>;
  /** Cards whose yes waits, by how many seconds: what they allow leaves Jess. */
  held: Record<string, number>;
}

export interface Posted {
  id: string;
  key: string | null;
  body: { version: number; answer: Schemas["Answer"] };
}

/** Jess taking an answer: applied, refused as set up, or not now while updating. */
function answering(state: State, reach: () => void) {
  return (url: URL, sent: Sent) => {
    reach();
    if (state.updating)
      return Response.json(
        { error: "updating", detail: "Jess is updating" },
        { status: 503, headers: { "Retry-After": "120" } },
      );
    const id = url.pathname.split("/")[3] ?? "";
    const body = sent.body as Posted["body"];
    state.posted.push({ id, key: sent.headers.get("Idempotency-Key"), body });
    const refused = state.refuse[id];
    if (refused)
      return Response.json(
        { error: "stale_decision", detail: "Refused", ...refused },
        { status: 409 },
      );
    const late = state.late[id];
    if (late) {
      const { current, summary } = late;
      state.open = state.open.map((c) => (c.id === id ? current : c));
      return Response.json({ change_set_id: null, summary, value: { card: current, summary } });
    }
    const open = state.open.find((c) => c.id === id);
    const answered = open && { ...open, state: "answered" };
    state.open = state.open.filter((c) => c.id !== id);
    const summary = `Answered ${id}`;
    return Response.json({
      change_set_id: `cs-${id}`,
      summary,
      value: {
        card: answered,
        summary,
        held_s: state.held[id] ?? 0,
        chat_id: state.chats[id] ?? null,
      },
    });
  };
}

/**
 * Jess with these open cards, for this week unless its state says today. Its `state` says what it got and sets how it answers: out of reach,
 * signed out, updating, or refusing an answer to a card as it would. `more`: the API's other answers it needs.
 */
export function fakeJess(cards: Card[], more: Record<string, Answer> = {}) {
  const state: State = {
    open: [...cards],
    today: [],
    posted: [] as Posted[],
    undone: [] as string[],
    offline: false,
    signedOut: false,
    updating: false,
    slowRead: null,
    refuse: {},
    late: {},
    held: {},
    chats: {},
  };
  const reach = () => {
    if (state.offline) throw new TypeError("Failed to fetch");
  };
  const fetch = serve({
    ...more,
    "GET /api/session": () => {
      reach();
      if (state.signedOut) return Response.json({ error: "signed_out" }, { status: 401 });
      return Response.json({ id: "s1" });
    },
    "GET /api/decisions": async () => {
      reach();
      const isToday = (c: Card) => state.today.includes(c.id);
      const inbox = {
        today: state.open.filter(isToday),
        this_week: state.open.filter((c) => !isToday(c)),
        no_rush: [],
      };
      await state.slowRead;
      return Response.json(inbox);
    },
    "POST /api/decisions/*/answer": answering(state, reach),
    "POST /api/activity/*/undo": (url) => {
      reach();
      const id = decodeURIComponent(url.pathname.split("/")[3] ?? "").replace(/^cs-/, "");
      state.undone.push(id);
      const back = cards.find((c) => c.id === id);
      if (back) state.open = [...state.open, back];
      return Response.json({ change_set_id: "u", summary: `Undid ${id}`, value: null });
    },
  });
  return { state, fetch };
}

/** The device going offline or back online, as the browser says it. */
export function setOnline(online: boolean) {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(online);
  window.dispatchEvent(new Event(online ? "online" : "offline"));
}
