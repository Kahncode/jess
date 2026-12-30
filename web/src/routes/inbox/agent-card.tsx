// The Inbox's card for what another agent of yours added (features §18b): each thing with Skip and a link to its page,
// then one answer for all. Its words are the agent's, so they are shown as text.

import { Link } from "@tanstack/react-router";

import { DecideBy, type DecideByProps } from "@/components/decision";
import { FoundCard, type FoundThing } from "@/components/found";
import { useAnswer } from "@/components/use-answer";
import { type Answer, type Answering, useCardKeys } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import type { BesideOf } from "@/routes/inbox/time-words";

interface Given {
  answer: Answer;
  label: string;
  pressed: "keep" | "discard";
}

/** Its title, and a link to its page. */
const thingOf = ({ id, title }: BesideOf<"agent">["items"][number]): FoundThing => ({
  id,
  name: title,
  became: "",
  at: (
    <Link
      className="link"
      to="/projects/$itemId"
      params={{ itemId: id }}
      aria-label={`Open ${title}`}
    >
      Open
    </Link>
  ),
});

export function AgentAdded({
  card,
  beside,
  decideBy,
  ...on
}: { card: Card; beside: BesideOf<"agent">; decideBy: DecideByProps } & Answering) {
  const keys = useCardKeys();
  const {
    card: ref,
    answer,
    beat,
    press,
  } = useAnswer<Given>((given) => {
    on.onAnswer(given.answer, given.label);
  }, on.onDone);
  const { payload } = card;
  const no = payload.template === "confirm" ? payload.no_label : "Leave out";
  const things = beside.items.map(thingOf);
  return (
    <FoundCard
      card={ref}
      title={payload.title}
      groups={[{ id: beside.key_id, things }]}
      discard={no}
      shortcuts={keys.question}
      chosen={beat ? answer?.pressed : null}
      onKeep={(kept, left_out) => {
        press({
          answer: { template: "confirm", confirmed: true, left_out },
          label: `Keep ${String(kept.length)}`,
          pressed: "keep",
        });
      }}
      onDiscard={() => {
        press({
          answer: { template: "confirm", confirmed: false },
          label: no,
          pressed: "discard",
        });
      }}
      foot={<DecideBy {...decideBy} />}
    />
  );
}
