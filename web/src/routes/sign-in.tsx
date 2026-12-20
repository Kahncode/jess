// Sign in (web/design/src/mockups/setup-signin.js): a passkey, or a code from the server when no device has one. Four
// states: Sign in, It didn't work, With a code, Too many wrong codes. Anyone without a session lands here (router.ts),
// then goes on to the address they asked for.

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { type SubmitEvent, useEffect, useRef, useState } from "react";

import { Button, LinkButton } from "@/components/button";
import { Field } from "@/components/field";
import { Logo } from "@/components/nav";
import { Card, Command, Line, Lines, Warning } from "@/components/surfaces";
import {
  createPasskeyWithCode,
  type SetupResult,
  type SignInResult,
  signInWithPasskey,
} from "@/lib/passkeys";
import { returnTo } from "@/lib/return-to";
import { SESSION_QUERY_KEY } from "@/lib/session";

type View = "passkey" | "code";

const UNREACHABLE = "I can't reach the server. Try again once it answers.";

const SIGN_IN_WARNINGS: Record<Exclude<SignInResult, "signed-in">, string> = {
  "no-passkey":
    "I couldn't sign you in: no passkey was given. Try again, or use one of the two ways below.",
  refused:
    "I couldn't sign you in: that passkey isn't one of mine. Try again, or use one of the two ways below.",
  unreachable: UNREACHABLE,
};

const CODE_WARNINGS: Record<Exclude<SetupResult, "signed-in">, string> = {
  "code-locked":
    "Five wrong codes, so that one no longer works. Run the command again for a new one.",
  "code-refused":
    "That code doesn't work: it's wrong, used, or more than 15 minutes old. Check it, or run the command again.",
  "no-passkey": "No passkey was created. Try again.",
  refused: "No passkey was created. Try again.",
  unreachable: UNREACHABLE,
};

export function SignInPage({ next }: { next?: string | undefined }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [view, setView] = useState<View>("passkey");
  const [warning, setWarning] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const busy = useRef(false);
  const usePasskey = useRef<HTMLButtonElement>(null);
  const switched = useRef(false);

  // Keyboard alone: back from the code, the focus is on the passkey again
  useEffect(() => {
    if (switched.current && view === "passkey") usePasskey.current?.focus();
  }, [view]);

  const show = (to: View) => {
    switched.current = true;
    setWarning(null);
    setView(to);
  };

  const run = async (
    attempt: () => Promise<SignInResult | SetupResult>,
    warnings: Record<string, string>,
  ) => {
    if (busy.current) return;
    busy.current = true;
    const result = await attempt();
    busy.current = false;
    if (result === "signed-in") {
      queryClient.setQueryData(SESSION_QUERY_KEY, true);
      void router.navigate({ href: returnTo(next) });
      return;
    }
    setWarning(warnings[result] ?? null);
  };

  const signIn = (otherDevice: boolean) => {
    void run(() => signInWithPasskey(otherDevice), SIGN_IN_WARNINGS);
  };
  const createPasskey = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    void run(() => createPasskeyWithCode(code), CODE_WARNINGS);
  };

  return (
    <main className="mx-auto grid w-full max-w-[520px] gap-6 px-6 pt-[56px] pb-[48px]">
      <div className="grid justify-items-start gap-2">
        <Logo size={120} />
        <span className="wordmark">jess</span>
      </div>
      {view === "passkey" ? (
        <>
          {warning ? (
            <>
              <h1>Sign in</h1>
              <Warning>{warning}</Warning>
            </>
          ) : (
            <div className="grid max-w-[60ch] gap-2">
              <h1>Sign in</h1>
              <p>With your fingerprint, your face or your device code.</p>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Button
              ref={usePasskey}
              action="passkey"
              variant="primary"
              onClick={() => {
                signIn(false);
              }}
            >
              Use your passkey
            </Button>
          </div>
          <Card>
            <h3>No passkey on this device?</h3>
            <Lines>
              <Line
                main="Use your phone, or another device"
                note="Your browser shows a code to scan"
                end={
                  <Button
                    action="forward"
                    small
                    onClick={() => {
                      signIn(true);
                    }}
                  >
                    Use another
                  </Button>
                }
              />
              <Line
                main="Start again from the server"
                note="When no device has a passkey for Jess any more"
                end={
                  <Button
                    action="forward"
                    small
                    onClick={() => {
                      show("code");
                    }}
                  >
                    Use a code
                  </Button>
                }
              />
            </Lines>
          </Card>
        </>
      ) : (
        <form className="contents" onSubmit={createPasskey}>
          <div className="grid max-w-[60ch] gap-2">
            <h1>Type the code from your server</h1>
            <p>Run this on the server. It prints a code that works once, for 15 minutes.</p>
          </div>
          <Command>jess setup-code</Command>
          {warning && <Warning>{warning}</Warning>}
          <Card>
            <Field
              label="Setup code"
              placeholder="Like 4F7K-29QM"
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
              Then this device gets a new passkey. Nothing else in Jess changes.
            </p>
          </Card>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" action="passkey" variant="primary">
              Create a passkey
            </Button>
            <span className="flex-1" />
            <LinkButton
              onClick={() => {
                show("passkey");
              }}
            >
              Back
            </LinkButton>
          </div>
        </form>
      )}
    </main>
  );
}
