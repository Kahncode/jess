// A card as it is shown to be answered, in the Inbox and in Today: the card itself, or why its answer came back.

import type { Answering } from "@/routes/inbox/answering";
import { InboxCard } from "@/routes/inbox/card";
import type { Shown } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { Refused } from "@/routes/inbox/parts";
import { useLater } from "@/routes/inbox/use-later";
import { useAnswers } from "@/shell/answers-context";

/** The card, with why its answer came back, if it did. */
export function ShownCard({
  shown,
  across,
  onLeft,
  ...on
}: {
  shown: Shown;
  /** Short answers beside each other. */
  across?: boolean | undefined;
  /** It was left for later. */
  onLeft?: (() => void) | undefined;
} & Answering) {
  const { forget } = useAnswers();
  const { card, refusal, closed } = shown;
  const onLater = useLater(card, onLeft);
  const onClose = () => {
    forget(card.id);
  };
  return (
    <div className="grid content-start gap-4">
      {refusal && <Refused because={refusal.because} onClose={closed ? onClose : undefined} />}
      {closed ? (
        <section className="card">
          <h3>{titleOf(card)}</h3>
        </section>
      ) : (
        <InboxCard
          card={card}
          soon={shown.group === "today"}
          across={across}
          onLater={onLater}
          {...on}
        />
      )}
    </div>
  );
}
