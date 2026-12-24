// Onboarding, your windows (setup-onboarding-1.js): the week Jess starts from, drawn and changed as in Settings, Schedule
// rules. Each change is saved as it is made; the button says this week is yours, changed or not.

import { useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Warning } from "@/components/surfaces";
import { refusalText } from "@/routes/settings/data";
import { Say, StepEnd } from "@/routes/setup/frame";
import { onboardingQuery } from "@/routes/setup/progress";
import { useStep, useStepSubmit } from "@/routes/setup/step";
import { WindowsEditor } from "@/routes/windows/editor";
import { useWrite } from "@/shell/undo-context";

export function WindowsStep() {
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
    <>
      <Say title="When do you do what?">
        A starting point. Drag to fit your week. For now these are wishes, not walls: you can make
        any of them strict later.
      </Say>
      {/* Beside the step's form, not in it: the editor has forms of its own */}
      <WindowsEditor />
      <form className="contents" onSubmit={submit}>
        {refused && <Warning>{refused}</Warning>}
        <StepEnd go="Use this week" action="confirm" busy={busy} />
      </form>
    </>
  );
}
