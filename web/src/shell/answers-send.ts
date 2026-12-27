// Sending one answer to a decision card (tech §1.16): its own POST, with the card's version and the idempotency key it
// was given when it was answered, so sending it again after a failure never applies it twice. What came back decides
// what happens to it: applied, refused for good, or kept to try again.

import { api, type Schemas } from "@/api/client";
import { CSRF_HEADER, IDEMPOTENCY_HEADER } from "@/lib/api";
import type { QueuedAnswer } from "@/lib/offline";
import { noteAnswer } from "@/lib/updating";

type Card = Schemas["DecisionView"];

/**
 * Why an answer was refused: the card changed, expired or was closed, the answer no longer fits it or holds a key, or
 * a calendar it needs can't be read.
 */
export type RefusedBecause =
  "changed" | "expired" | "answered" | "dismissed" | "unfit" | "unread" | "key";

export type Delivered =
  /** `open`: it came too late to be done, and the card asks again with what is there now. */
  | {
      kind: "sent";
      changeSetId: string | null;
      summary: string;
      open: boolean;
      title: string;
      /** What leaves Jess waits until then, in ms since the epoch; null when nothing waits. */
      heldUntil: number | null;
      /** The chat Jess opened from the answer, where it goes on. */
      chatId: string | null;
    }
  | { kind: "refused"; because: RefusedBecause; card: Card | null }
  /** The card no longer exists. */
  | { kind: "gone" }
  | { kind: "signed-out" }
  /** Jess can't be reached or is updating: kept, to send later. */
  | { kind: "wait" };

interface Stale {
  error?: unknown;
  reason?: unknown;
  current?: Card;
}

const STALE: readonly string[] = ["changed", "expired", "answered", "dismissed"];

function refused(status: number, body: Stale | undefined): Delivered {
  if (status === 401) return { kind: "signed-out" };
  if (status === 404) return { kind: "gone" };
  if (status === 409 && body?.error === "stale_decision" && STALE.includes(String(body.reason)))
    return { kind: "refused", because: body.reason as RefusedBecause, card: body.current ?? null };
  if (status === 409 && body?.error === "calendar_unread")
    return { kind: "refused", because: "unread", card: null };
  if (body?.error === "key_in_answer") return { kind: "refused", because: "key", card: null };
  if (status === 409 || status === 422) return { kind: "refused", because: "unfit", card: null };
  // 503 while updating, or anything else on the server's side: it may go through later
  return { kind: "wait" };
}

/** Send one answer. Never throws: a network failure is `wait`. */
export async function deliver(entry: QueuedAnswer): Promise<Delivered> {
  // Counted from before it went, so the app never offers Undo longer than Jess waits
  const from = Date.now();
  try {
    const { data, error, response } = await api.POST("/api/decisions/{decision_id}/answer", {
      params: { path: { decision_id: entry.decisionId } },
      body: { version: entry.version, answer: entry.answer },
      headers: { [CSRF_HEADER]: "1", [IDEMPOTENCY_HEADER]: entry.key },
    });
    noteAnswer(response, error);
    if (response.ok && data)
      return {
        kind: "sent",
        changeSetId: data.change_set_id,
        open: data.value.card.state === "open",
        summary: data.summary ?? data.value.summary,
        title: data.value.card.payload.title,
        heldUntil: data.value.held_s ? from + data.value.held_s * 1000 : null,
        chatId: data.value.chat_id ?? null,
      };
    return refused(response.status, error);
  } catch {
    return { kind: "wait" };
  }
}
