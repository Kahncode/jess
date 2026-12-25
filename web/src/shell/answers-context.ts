// What screens use of the answers to decision cards (AnswersProvider, shell/answers.tsx): give an answer, and see which
// cards wait to be sent, were applied, or came back refused.

import { createContext, useContext } from "react";

import type { Schemas } from "@/api/client";
import type { QueuedAnswer } from "@/lib/offline";
import type { RefusedBecause } from "@/shell/answers-send";

type Card = Schemas["DecisionView"];

/** An answer Jess refused: why, and the card as it is now, when it said. */
export interface Refusal {
  because: RefusedBecause;
  card: Card | null;
}

let reads = 0;

/** A read of the Inbox begins: its number, counting up. */
export function beginRead(): number {
  return ++reads;
}

/** The number of the last read begun, which may still be on its way. */
export function lastRead(): number {
  return reads;
}

export interface Answers {
  /** Answers not sent yet, oldest first. */
  queued: readonly QueuedAnswer[];
  /** The last read of the Inbox begun when Jess applied an answer, by card id: up to it, a read may have the card. */
  sentAt: Readonly<Record<string, number>>;
  /** Answers refused, by card id: the card is back. */
  refused: Readonly<Record<string, Refusal>>;
  /**
   * Answer a card: it counts at once, and goes now or as soon as Jess can be reached. `onPutBack` runs when Undo takes
   * it out of the queue before it went.
   */
  answer: (card: Card, answer: Schemas["Answer"], label: string, onPutBack?: () => void) => void;
  /** Put a refused card's note away. */
  forget: (cardId: string) => void;
  /** Try sending what waits now: Jess answered again. */
  retry: () => void;
}

export const AnswersContext = createContext<Answers | null>(null);

export function useAnswers(): Answers {
  const value = useContext(AnswersContext);
  if (!value) throw new Error("useAnswers needs the AnswersProvider of the app's frame");
  return value;
}
