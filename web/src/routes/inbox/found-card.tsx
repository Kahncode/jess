// The Inbox's card for what was found in outside material (daily-1-mail.js, What a thread holds): Skip and Keep for each
// thing, by project, then one answer for all. While its things can't be read, as offline, the plain question stands.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { DecideBy, type DecideByProps } from "@/components/decision";
import { FoundCard } from "@/components/found";
import { useAnswer } from "@/components/use-answer";
import { useFoundGroups } from "@/routes/added/use-found";
import { isProposed, type Thing } from "@/routes/added/words";
import { type Answer, type Answering, useCardKeys } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import { foundNote } from "@/routes/inbox/mail-words";
import { besideOf } from "@/routes/inbox/time-words";
import { reviewQuery } from "@/shell/adding/queries";
import { useFormat } from "@/shell/format";

interface Given {
  answer: Answer;
  label: string;
  pressed: "keep" | "discard";
}

export function FoundThings({
  card,
  decideBy,
  otherwise,
  ...on
}: { card: Card; decideBy: DecideByProps; otherwise: ReactNode } & Answering) {
  const keys = useCardKeys();
  const format = useFormat();
  const beside = besideOf(card, "capture");
  const { data } = useQuery(reviewQuery(beside?.capture_id ?? ""));
  // What was answered stays drawn while its card steps out, whatever Jess has made of it by then
  const [answered, setAnswered] = useState<Thing[] | null>(null);
  const proposed = answered ?? data?.things.filter(isProposed) ?? [];
  const groups = useFoundGroups(proposed);
  const {
    card: ref,
    answer,
    beat,
    press,
  } = useAnswer<Given>((given) => {
    setAnswered(proposed);
    on.onAnswer(given.answer, given.label);
  }, on.onDone);
  if (!proposed.length) return otherwise;
  return (
    <FoundCard
      card={ref}
      title={card.payload.title}
      note={foundNote(format, beside?.read)}
      groups={groups}
      discard="Skip all"
      shortcuts={keys.question}
      chosen={beat ? answer?.pressed : null}
      onKeep={(kept, left_out) => {
        const label = `Keep ${String(kept.length)}`;
        press({
          answer: { template: "confirm", confirmed: true, left_out },
          label,
          pressed: "keep",
        });
      }}
      onDiscard={() => {
        const answer: Answer = { template: "confirm", confirmed: false };
        press({ answer, label: "Skip all", pressed: "discard" });
      }}
      foot={<DecideBy {...decideBy} />}
    />
  );
}
