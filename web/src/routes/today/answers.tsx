// What must be decided today, answered in place (daily-1-today.js): the Inbox's own cards of today, so an answer here is
// the same as there. An approval opens in the Inbox, where all it does is shown. Everything else that waits is under
// Can wait. How to work with me answers the cards about its lines in the same way.

import { useEffect, useRef, useState } from "react";

import { Icon } from "@/components/icon";
import { Dot } from "@/components/surfaces";
import type { Shown } from "@/routes/inbox/data";
import { rowIcon, rowNote } from "@/routes/inbox/row-words";
import { ShownCard } from "@/routes/inbox/shown-card";
import { useAnswerCard } from "@/routes/inbox/use-answer-card";
import { useFormat } from "@/shell/format";
import { KeysContext } from "@/shell/shortcut-registry";
import { LinkRow, Section } from "./parts";

const SHOWN_WAITING = 3;
// Several cards are open at once, so no key answers one: none is shown
const NO_KEYS = {};
const always = () => true;
const inboxAt = (id: string) => `/inbox?open=${encodeURIComponent(id)}`;

/** The cards to draw: those of today, each answered one in its place until it has stepped out. */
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
    const target = next?.item(Math.min(at, next.length - 1)) ?? document.querySelector(".today h1");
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

function ApprovalLink({ shown }: { shown: Shown }) {
  const format = useFormat();
  const { card } = shown;
  const note = rowNote(card, format);
  const by = card.decide_by
    ? `Decide by ${format.when(card.decide_by)}`
    : card.expires_at && `Expires ${format.when(card.expires_at)}`;
  return (
    <a className="card today-ask" href={inboxAt(card.id)}>
      <span className="flex items-center gap-2">
        <Icon name={rowIcon(shown)} />
        <b className="grow">{card.payload.title}</b>
        <Icon name="right" />
      </span>
      {note && <span className="muted">{note}</span>}
      {by && (
        <span className="small flex items-center gap-2">
          <Dot status="soon" />
          {by}
        </span>
      )}
    </a>
  );
}

/** `back`: the page a step an answer opens comes back to. */
export function Answers({
  cards,
  back = "/today",
}: {
  cards: readonly Shown[];
  back?: string | undefined;
}) {
  const answerCard = useAnswerCard(back);
  const { drawn, leave, left, keyOf } = useSteppingOut(cards);
  const { list, goes } = useFocusOnwards();
  if (!drawn.length) return null;
  return (
    <KeysContext value={NO_KEYS}>
      <div className="grid gap-4" ref={list}>
        {drawn.map((shown, at) => (
          <div key={keyOf(shown)} role="group" aria-label={shown.card.payload.title} tabIndex={-1}>
            {shown.card.payload.template === "approve" && !shown.closed ? (
              <ApprovalLink shown={shown} />
            ) : (
              <ShownCard
                shown={shown}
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

/** The others, the first few by when they are needed, and how many more are in the Inbox. */
export function CanWait({ cards }: { cards: readonly Shown[] }) {
  const format = useFormat();
  if (!cards.length) return null;
  // One more is shown as itself, not as "1 more"
  const shown = cards.length <= SHOWN_WAITING + 1 ? cards : cards.slice(0, SHOWN_WAITING);
  const more = cards.slice(shown.length);
  return (
    <Section title="Can wait">
      {shown.map((each) => (
        <LinkRow
          key={each.card.id}
          href={inboxAt(each.card.id)}
          icon={rowIcon(each)}
          title={each.card.payload.title}
          note={rowNote(each.card, format)}
          right={each.card.decide_by ? format.day(each.card.decide_by) : undefined}
        />
      ))}
      {more[0] && (
        <LinkRow
          href={inboxAt(more[0].card.id)}
          icon="inbox"
          title={`${String(more.length)} more in your inbox`}
        />
      )}
    </Section>
  );
}
