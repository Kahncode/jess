// Onboarding, trust (setup-onboarding-2.js): when Jess acts alone and when it asks, before it does anything for you.
// Nothing is chosen here: a permission is given on a card, or in Settings.

import { useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Card, Chip, Line, Lines, Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { onboardingQuery } from "@/routes/setup/progress";
import { useStep, useStepSubmit } from "@/routes/setup/step";
import { useWrite } from "@/shell/undo-context";

const HOW: [what: string, note: string, asks: string][] = [
  ["Plan your day", "You can undo any of it", "Tells you after"],
  ["Send, invite, share or delete", "Anything that reaches someone else", "Asks first"],
  ["Spend money", "With your passkey", "Always asks"],
  ["Anything new", "Also what a connection adds later", "Asks first"],
];

export function TrustStep() {
  const write = useWrite();
  const queryClient = useQueryClient();
  const { step } = useStep();
  const { submit, busy, refused } = useStepSubmit(
    async () => {
      const body = { key: step.id };
      const { value } = await write((init) =>
        api.POST("/api/onboarding/confirm", { body, ...init }),
      );
      queryClient.setQueryData(onboardingQuery.queryKey, value);
    },
    (error) => refusalText(error, {}),
  );
  return (
    <form className="contents" onSubmit={submit}>
      <Say title="I ask before I act for you">
        What only affects you, I do when you ask, and you can undo it. To stop a question for good,
        tick &quot;Don&apos;t ask again&quot; on its card. You can take it back.
      </Say>
      <Card>
        <Lines>
          {HOW.map(([what, note, asks]) => (
            <Line key={what} main={what} note={note} end={<Chip>{asks}</Chip>} />
          ))}
        </Lines>
      </Card>
      {refused && <Warning>{refused}</Warning>}
      <StepEnd go="Continue" busy={busy} />
    </form>
  );
}
