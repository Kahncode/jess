// Onboarding, Recovery kit (setup-onboarding-1.js): the command that shows the kit on your server, and its check code.
// The right code saves the current version, then the wizard goes on. Going through it again once it is saved says so,
// with nothing left to type.

import { useQuery } from "@tanstack/react-query";

import { Command } from "@/components/command";
import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { Say, StepEnd } from "@/routes/setup/frame";
import { StepContext, useStep, useStepSubmit } from "@/routes/setup/step";
import {
  KIT_COMMAND,
  kitQuery,
  kitRefusal,
  useCheckKit,
  useCodeField,
} from "@/routes/settings/recovery-kit";

function KitForm({ saved }: { saved: number | null }) {
  const flow = useStep();
  const check = useCheckKit();
  const { code, field } = useCodeField();
  const { submit, busy, refused } = useStepSubmit(
    () => (saved === null ? check(code) : Promise.resolve()),
    kitRefusal,
  );
  return (
    <form className="contents" onSubmit={submit}>
      <Say title="Save your recovery kit">
        If you ever lose the server, this file brings everything back. Without it, your saved
        connections and keys can&apos;t be opened again, not even by me.
      </Say>
      {refused && <Warning>{refused}</Warning>}
      <Card>
        <div className="sec">
          <span className="label">On your server, run</span>
          <Command>{KIT_COMMAND}</Command>
          <p className="small muted">
            It shows the kit there, never here: it holds the key to your vault. Keep it in your
            password manager.
          </p>
        </div>
        {saved === null ? (
          <Field label="Check code, from the last line of the kit" {...field} />
        ) : (
          <p>
            Kit version <span className="num">{saved}</span> is saved.
          </p>
        )}
      </Card>
      {saved === null ? (
        <StepEnd go="Check the code" action="confirm" busy={busy} />
      ) : (
        <StepContext value={{ ...flow, skip: null }}>
          <StepEnd go="Continue" busy={busy} />
        </StepContext>
      )}
    </form>
  );
}

export function KitStep() {
  const { data: kit } = useQuery(kitQuery);
  if (kit === undefined) return null;
  return <KitForm saved={kit?.saved_at ? kit.version : null} />;
}
