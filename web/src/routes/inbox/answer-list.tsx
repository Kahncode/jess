// Several of the Inbox's cards, answered in place where they are about: those of today in Today, a note's questions in
// its review. An answer is the same as in the Inbox, and the answered card steps out where it was.

import { type ReactNode, useEffect, useRef, useState } from "react";

import type { Shown } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { ShownCard } from "@/routes/inbox/shown-card";
import { useAnswerCard } from "@/routes/inbox/use-answer-card";
import { KeysContext } from "@/shell/shortcut-registry";

// Several cards are open at once, so no key answers one: none is shown
const NO_KEYS = {};
const always = () => true;

/** The cards to draw: each answered one in its place until it has stepped out. */
function useSteppingOut(cards: readonly Shown[]) {
  const [leaving, setLeaving] = useState<{ shown: Shown; at: number }[]>([]);
  // How often each came back: it is then drawn anew
  const [turns, setTurns] = useState<Record<string, number>>({});
  const drawn = cards.filter(({ card }) => !leaving.some(({ shown }) => shown.card.id === card.id));
  for (const { shown, at } of leaving) drawn.splice(at, 0, shown);
  const leave = (shown: Shown) => {
    setLeaving([...leaving, { shown, at: drawn.indexOf(shown) }].sort((a, b) => a.at - b.at));
  };
  const left = (id: string) => {
    setLeaving((was) => was.filter(({ shown }) => shown.card.id !== id));
    setTurns((was) => ({ ...was, [id]: (was[id] ?? 0) + 1 }));
  };
  const keyOf = ({ card }: Shown) =>
    `${card.id}:${String(card.version)}:${String(turns[card.id] ?? 0)}`;
  return { drawn, leave, left, keyOf };
}

/** After an answer, focus goes on to the next question, or to the page's title; not when you moved it yourself. */
function useFocusOnwards() {
  const list = useRef<HTMLDivElement>(null);
  const from = useRef<number | null>(null);
  useEffect(() => {
    const at = from.current;
    if (at === null) return;
    from.current = null;
    if (document.activeElement !== document.body) return;
    const next = list.current?.children;
    const target =
      next?.item(Math.min(at, next.length - 1)) ?? document.querySelector("main h1[tabindex]");
    if (target instanceof HTMLElement) target.focus();
  });
  return {
    list,
    /** The card at this place is about to go. */
    goes: (at: number) => {
      const card = list.current?.children.item(at);
      const active = document.activeElement;
      if (active === document.body || card?.contains(active)) from.current = at;
    },
  };
}

export interface AnswerListProps {
  cards: readonly Shown[];
  /** The page that what an answer opens comes back to. */
  back: string;
  /** What is drawn in a card's place, when it isn't answered here. */
  instead?: (shown: Shown) => ReactNode;
  /** Short answers beside each other. */
  across?: boolean;
}

export function AnswerList({ cards, back, instead, across }: AnswerListProps) {
  const answerCard = useAnswerCard(back);
  const { drawn, leave, left, keyOf } = useSteppingOut(cards);
  const { list, goes } = useFocusOnwards();
  if (!drawn.length) return null;
  return (
    <KeysContext value={NO_KEYS}>
      <div className="grid gap-4" ref={list}>
        {drawn.map((shown, at) => (
          <div key={keyOf(shown)} role="group" aria-label={titleOf(shown.card)} tabIndex={-1}>
            {instead?.(shown) ?? (
              <ShownCard
                shown={shown}
                across={across}
                armed={always}
                onAnswer={(value, label) => {
                  leave(shown);
                  answerCard(shown.card, value, label);
                }}
                onDone={() => {
                  goes(at);
                  left(shown.card.id);
                }}
              />
            )}
          </div>
        ))}
      </div>
    </KeysContext>
  );
}
