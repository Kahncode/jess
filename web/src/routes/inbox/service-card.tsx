// The Inbox's cards about a service (features §18b, tech §5.2): one I found and propose to connect, one whose sign-in
// ended, one that changed its tools. What it is about opens in Connections, and that answers nothing: my card goes once
// you said so there. Only "Not now" is an answer.

import { useRouter } from "@tanstack/react-router";

import type { Action } from "@/components/actions";
import { type ButtonAnswer, type DecideByProps, DecisionCard } from "@/components/decision";
import { Markdown } from "@/components/markdown";
import { useCardKeys, type Answering } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import { serviceAddress } from "@/routes/inbox/service-words";

const LATER = "later";
const ACTIONS: Record<string, Action> = { reconnect: "connect", [LATER]: "later" };

export function ServiceCard({
  card,
  decideBy,
  ...on
}: { card: Card; decideBy: DecideByProps } & Answering) {
  const keys = useCardKeys();
  const router = useRouter();
  const { payload } = card;
  const address = serviceAddress(card);
  if (payload.template !== "choose" || address === null) return null;
  const buttons = payload.options.map(({ key: id, label }, i): ButtonAnswer => {
    const answer = { id, label, action: ACTIONS[id] ?? "show", shortcut: keys.question[i] };
    if (id === LATER) return answer;
    return { ...answer, primary: i === 0, onOpen: () => void router.navigate({ href: address }) };
  });
  return (
    <DecisionCard
      question={payload.title}
      why={payload.line && <Markdown className="muted" text={payload.line} />}
      decideBy={decideBy}
      answers={{ kind: "confirm", buttons }}
      onAnswer={(id) => {
        const label = buttons.find((button) => button.id === id)?.label ?? id;
        on.onAnswer({ template: "choose", option: id }, label);
      }}
      onDone={on.onDone}
    />
  );
}
