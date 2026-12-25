// A card as it is shown to be answered, in the Inbox and in Today: the card itself, or why its answer came back.

import { type Answering, InboxCard } from "@/routes/inbox/card";
import type { Shown } from "@/routes/inbox/data";
import { Refused } from "@/routes/inbox/parts";
import { useAnswers } from "@/shell/answers-context";

/** The card, with why its answer came back, if it did. */
export function ShownCard({ shown, ...on }: { shown: Shown } & Answering) {
  const { forget } = useAnswers();
  const { card, refusal, closed } = shown;
  const onClose = () => {
    forget(card.id);
  };
  return (
    <div className="grid content-start gap-4">
      {refusal && <Refused because={refusal.because} onClose={closed ? onClose : undefined} />}
      {closed ? (
        <section className="card">
          <h3>{card.payload.title}</h3>
        </section>
      ) : (
        <InboxCard card={card} soon={shown.group === "today"} {...on} />
      )}
    </div>
  );
}
