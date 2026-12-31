// What every card of the Inbox is given to be answered, and the keys its answers show.

import type { Card } from "@/routes/inbox/data";
import { useShortcutKey } from "@/shell/shortcut-registry";

export type Answer = Card["answer"] & object;

/**
 * How long a card that took the place of an answered one ignores presses, when it asks for a yes: a second tap meant for
 * the question before lands on nothing.
 */
export const ARMING_MS = 600;

export interface Answering {
  /** The answer, and what it is in words. */
  onAnswer: (answer: Answer, label: string) => void;
  onDone: () => void;
  /** Whether a press counts now; see `ApprovalCard`. */
  armed: () => boolean;
}

/** The keys of a question's answers, in order, and of an approval's: they never share one. */
export function useCardKeys() {
  const question = [useShortcutKey("one"), useShortcutKey("two"), useShortcutKey("three")];
  const change = useShortcutKey("change");
  return { question, yes: useShortcutKey("yes"), change, no: useShortcutKey("no") };
}
