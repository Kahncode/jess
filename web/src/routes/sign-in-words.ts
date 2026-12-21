// Why signing in or creating a passkey didn't work, in Jess's words: on Sign in, and in the onboarding's first step.

import type { SetupResult, SignInResult } from "@/lib/passkeys";

const UNREACHABLE = "I can't reach the server. Try again once it answers.";

export const SIGN_IN_WARNINGS: Record<Exclude<SignInResult, "signed-in">, string> = {
  "no-passkey":
    "I couldn't sign you in: no passkey was given. Try again, or use one of the two ways below.",
  refused:
    "I couldn't sign you in: that passkey isn't one of mine. Try again, or use one of the two ways below.",
  unreachable: UNREACHABLE,
};

export const CODE_WARNINGS: Record<Exclude<SetupResult, "signed-in">, string> = {
  "code-locked":
    "Five wrong codes, so that one no longer works. Run the command again for a new one.",
  "code-refused":
    "That code doesn't work: it's wrong, used, or more than 15 minutes old. Check it, or run the command again.",
  "no-passkey": "No passkey was created. Try again.",
  refused: "No passkey was created. Try again.",
  unreachable: UNREACHABLE,
};
