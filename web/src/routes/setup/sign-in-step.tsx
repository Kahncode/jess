// Onboarding, Sign in (setup-onboarding-1.js): the setup code from the server creates this device's passkey, and the
// instance's user with the first one. Shown without a session; the next steps need one.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Field } from "@/components/field";
import { Card, Warning } from "@/components/surfaces";
import { createPasskeyWithCode } from "@/lib/passkeys";
import { SESSION_QUERY_KEY } from "@/lib/session";
import { Say, StepEnd } from "@/routes/setup/frame";
import { StepRefused, useStepSubmit } from "@/routes/setup/step";
import { CODE_WARNINGS } from "@/routes/sign-in-words";

export function SignInStep() {
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const { submit, refused } = useStepSubmit(
    async () => {
      const result = await createPasskeyWithCode(code);
      if (result !== "signed-in") {
        throw new StepRefused(CODE_WARNINGS[result]);
      }
      queryClient.setQueryData(SESSION_QUERY_KEY, true);
    },
    () => CODE_WARNINGS.unreachable,
  );

  return (
    <form className="contents" onSubmit={submit}>
      <Say title="I'm Jess. Let's make this yours.">
        A few questions, one at a time. You can stop at any step and come back.
      </Say>
      {refused && <Warning>{refused}</Warning>}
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
