// The card of the weekly review, in the Inbox.

import { useRouter } from "@tanstack/react-router";

import { type ButtonAnswer, DecisionCard } from "@/components/decision";
import { Markdown } from "@/components/markdown";
import { type Answering, useCardKeys } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";

/** The weekly review: Start opens it and answers nothing, so the card stays until the review is done or skipped. */
export function WeeklyReview({ card, ...on }: { card: Card } & Answering) {
  const keys = useCardKeys();
  const router = useRouter();
  const payload = card.payload;
  if (payload.template !== "choose") return null;
  const buttons = payload.options.map(({ key: id, label }, i): ButtonAnswer => {
    const answer = { id, label, shortcut: keys.question[i] };
    return id === "start"
      ? {
          ...answer,
          action: "run",
          primary: true,
          onOpen: () => void router.navigate({ href: "/review" }),
        }
      : { ...answer, action: "skip" };
  });
  return (
    <DecisionCard
      question={payload.title}
      why={payload.line && <Markdown className="muted" text={payload.line} />}
      decideBy={{ text: "It stays here until you do it or skip it." }}
      answers={{ kind: "confirm", buttons }}
      onAnswer={(id) => {
        const label = buttons.find((button) => button.id === id)?.label ?? id;
        on.onAnswer({ template: "choose", option: id }, label);
      }}
      onDone={on.onDone}
    />
  );
}
