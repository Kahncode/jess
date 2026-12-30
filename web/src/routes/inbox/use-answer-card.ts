// Answering a card, in the Inbox and in Today alike: it counts at once, and what it asks for opens.

import { useRouter } from "@tanstack/react-router";

import type { Answering } from "@/routes/inbox/answering";
import type { Card } from "@/routes/inbox/data";
import { opensSecret } from "@/routes/settings/connections-data";
import { opensHomeRoute } from "@/routes/settings/home-route-data";
import { opensStep, stepAddress } from "@/routes/setup/data";
import { useAnswers } from "@/shell/answers-context";

export type AnswerValue = Parameters<Answering["onAnswer"]>[0];

/** Answer a card. `back`: the page a step its answer opens comes back to. */
export function useAnswerCard(back: string) {
  const answers = useAnswers();
  const router = useRouter();
  return (card: Card, value: AnswerValue, label: string, onPutBack?: () => void) => {
    answers.answer(card, value, label, onPutBack);
    // Something new to set up: its step opens, then this page again
    const step = opensStep(card, value);
    if (step) void router.navigate({ href: stepAddress(step, back) });
    const home = opensHomeRoute(card, value);
    if (home) void router.navigate({ href: home });
    // A secret about to stop working: it opens in Settings, ready for its new value
    const secret = opensSecret(card, value);
    if (secret) void router.navigate({ href: secret });
  };
}
