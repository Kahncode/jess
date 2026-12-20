// Onboarding, Sign in (setup-onboarding-1.js): the setup code from the server creates this device's passkey, and the
// instance's user with the first one. Shown without a session; the next steps need one.

import { useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useRef, useState } from "react";

import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { createPasskeyWithCode } from "@/lib/passkeys";
import { SESSION_QUERY_KEY } from "@/lib/session";
import { Say, StepEnd } from "@/routes/setup/frame";
import { useStep } from "@/routes/setup/step";
import { CODE_WARNINGS } from "@/routes/sign-in-words";

export function SignInStep() {
  const { next } = useStep();
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const [warning, setWarning] = useState<string | null>(null);
  const busy = useRef(false);

  const submit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy.current) return;
    busy.current = true;
    const result = await createPasskeyWithCode(code);
    busy.current = false;
    if (result === "signed-in") {
      queryClient.setQueryData(SESSION_QUERY_KEY, true);
      next();
      return;
    }
    setWarning(CODE_WARNINGS[result]);
  };

  return (
    <form className="contents" onSubmit={(event) => void submit(event)}>
      <Say title="I'm Jess. Let's make this yours.">
        A few questions, one at a time. You can stop at any step and come back.
      </Say>
      {warning && <Warning>{warning}</Warning>}
      <Card>
        <Field
          label="Setup code"
          placeholder="Shown on your server, like 4F7K-29QM"
          value={code}
          onChange={(event) => {
            setCode(event.target.value);
          }}
          autoComplete="one-time-code"
          autoCapitalize="characters"
          spellCheck={false}
          required
          autoFocus
        />
        <p className="small muted">
          It works once and proves this server is yours. After that you sign in with a passkey: your
          fingerprint, face or device code. There is no password.
        </p>
      </Card>
      <StepEnd go="Create a passkey" action="passkey" />
    </form>
  );
}
