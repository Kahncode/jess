// The cards of a chat (features §9b): a question and an approval as the Inbox draws them, so an answer here is the same
// as there. Several fields are on screen, so no key answers a card here and none is shown.

import { type ReactNode, useState } from "react";

import { InboxCard } from "@/routes/inbox/card";
import type { Card } from "@/routes/inbox/data";
import { Refused } from "@/routes/inbox/parts";
import { useAnswerCard } from "@/routes/inbox/use-answer-card";
import { useAnswers } from "@/shell/answers-context";
import { KeysContext } from "@/shell/shortcut-registry";

const NO_KEYS = {};
const always = () => true;

/** A card to answer here; gone once it is, and back when the answer is refused, with the reason, or came too late. */
export function ChatCard({
  card,
  back,
  foot,
  armed = always,
}: {
  card: Card;
  back: string;
  foot?: ReactNode;
  /** Whether a press counts now; see `ApprovalCard`. */
  armed?: (() => boolean) | undefined;
}) {
  const answerCard = useAnswerCard(back);
  const { queued, refused, forget } = useAnswers();
  // The version answered: one whose answer came too late stays open, as a newer one
  const [answered, setAnswered] = useState(0);
  const refusal = refused[card.id];
  const waits = queued.some(({ decisionId }) => decisionId === card.id);
  if ((answered >= card.version || waits) && !refusal) return null;
  // A refusal says what the card is now, which this chat may not have read yet
  const now = refusal?.card && refusal.card.version > card.version ? refusal.card : card;
  if (now.state !== "open" && !refusal) return null;
  if (now.state !== "open" && refusal)
    return (
      <div className="grid gap-2">
        <Refused
          because={refusal.because}
          onClose={() => {
            forget(card.id);
          }}
        />
        <section className="card">
          <h3>{now.payload.title}</h3>
        </section>
      </div>
    );
  return (
    <KeysContext value={NO_KEYS}>
      <div className="grid gap-2">
        {refusal && <Refused because={refusal.because} />}
        <InboxCard
          key={now.version}
          card={now}
          soon={false}
          armed={armed}
          onAnswer={(value, label) => {
            answerCard(now, value, label, () => {
              setAnswered(0);
            });
          }}
          onDone={() => {
            setAnswered(now.version);
          }}
        />
        {foot && <p className="small muted">{foot}</p>}
      </div>
    </KeysContext>
  );
}
