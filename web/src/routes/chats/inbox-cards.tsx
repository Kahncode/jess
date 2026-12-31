// The Inbox's cards in a chat (daily-3-talk.js, "About an Inbox card"): the one in hand under what was said, the
// Inbox's own, which stays while you talk about it; each answered one as a line where it was; and beside the chat, what
// waits in the Inbox and where you are in it. Jess brings the next one itself: nothing here calls a model.

import { useEffect, useRef, useState } from "react";

import { Dot, Line, Lines, type Status } from "@/components/surfaces";
import { ARMING_MS } from "@/routes/inbox/answering";
import { CardAsides } from "@/routes/inbox/asides";
import { type Card, useInbox } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { useFormat } from "@/shell/format";
import { ChatCard } from "./chat-card";
import type { Chat } from "./data";
import { answerWords, inHand } from "./words";

// The first ones that wait: what is beside the card comes under them
const MOST_NEXT = 6;

function NextIs({ card }: { card: Card }) {
  return <p className="small muted">Next in your Inbox: {titleOf(card)}</p>;
}

/** A card that is closed, where it was: which came next, and what you answered. */
export function ClosedCard({ card, first }: { card: Card; first: boolean }) {
  const format = useFormat();
  return (
    <div className="grid gap-2">
      {!first && <NextIs card={card} />}
      <p className="small muted">{answerWords(format, card)}</p>
    </div>
  );
}

/** Whether a press counts on the card in hand: not in its first moment, when it came after another one. */
function useArming(followed: boolean) {
  const from = useRef(Infinity);
  useEffect(() => {
    from.current = followed ? Date.now() + ARMING_MS : 0;
  }, [followed]);
  return () => Date.now() >= from.current;
}

function InHand({ card, back, followed }: { card: Card; back: string; followed: boolean }) {
  return <ChatCard card={card} back={back} armed={useArming(followed)} />;
}

/** The card in hand, or that the Inbox is empty once the last one is answered. */
export function CardInHand({ chat, back }: { chat: Chat; back: string }) {
  const { query, cards } = useInbox();
  const card = inHand(chat);
  // The one the chat opened with: any other took the place of one just closed
  const [opened] = useState(card?.id);
  if (!chat.cards.length) return null;
  if (card)
    return (
      <div className="grid gap-4">
        {chat.cards.length > 1 && <NextIs card={card} />}
        <InHand key={card.id} card={card} back={back} followed={card.id !== opened} />
      </div>
    );
  return query.data && !cards.length ? (
    <p className="muted">Nothing else waits in your Inbox.</p>
  ) : null;
}

function Place({ card, word, dot }: { card: Card; word: string; dot: Status }) {
  return (
    <Line
      main={titleOf(card)}
      end={
        <span className="small flex items-center gap-2">
          <Dot status={dot} />
          {word}
        </span>
      }
    />
  );
}

/** Beside the chat: the cards it went through, the one in hand, those that wait, then what is beside the one in hand. */
export function InYourInbox({ chat }: { chat: Chat }) {
  const { cards } = useInbox();
  const card = inHand(chat);
  if (!chat.cards.length) return null;
  const known = new Set(chat.cards.map(({ id }) => id));
  const next = cards.filter((shown) => !shown.closed && !known.has(shown.card.id));
  const more = next.length - MOST_NEXT;
  return (
    <>
      <section className="sec">
        <h3>In your Inbox</h3>
        <Lines>
          {chat.cards
            .filter(({ id }) => id !== card?.id)
            .map((each) => (
              <Place
                key={each.id}
                card={each}
                word={each.state === "answered" ? "Answered" : "Closed"}
                dot="done"
              />
            ))}
          {card && <Place card={card} word="Now" dot="active" />}
          {next.slice(0, MOST_NEXT).map((shown) => (
            <Place key={shown.card.id} card={shown.card} word="Next" dot="idle" />
          ))}
        </Lines>
        {more > 0 && <p className="small muted">And {more} more</p>}
      </section>
      {card && <CardAsides card={card} />}
    </>
  );
}
