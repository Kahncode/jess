// Reconnect, in one tap, wherever an account is (features §18b): a new sign-in at Google when that is what is missing,
// else the account is read again now. Nothing that was read is deleted either way. When Google refuses the app itself,
// its guide opens: a sign-in can't work before.

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { forgetReturn, leaveFor } from "@/lib/leaving";
import type { Problem } from "@/routes/settings/account-words";
import { clientGuide } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";

export interface ToReconnect {
  connection: string;
  /** Null: it works, and its sign-in is about to end. */
  problem: Problem | null;
  /** The page to come back to from Google, null for Settings. */
  from?: string | null;
}

const SIGN_IN: readonly Problem[] = ["not_signed_in", "sign_in_ended", "permission_missing"];
const CLIENT: Problem = "client_refused";
/** Whether Reconnect goes to Google for it, or to the guide that comes before. */
export const atGoogle = (problem: Problem) => problem === CLIENT || SIGN_IN.includes(problem);

const REFUSED = {
  not_found: "This account was removed already.",
  sign_in_failed: "Google refused to start a sign-in. Try again.",
  secrets_unavailable: "My vault doesn't answer, so I can't sign in. Try again.",
  vault_cannot_open: "I can't open my vault, so I can't sign in.",
  updating: "I'm updating, back shortly. Try again then.",
};
const READING = "I'm reading it again. This goes away once it works.";
const SAME = "I tried again just now, and nothing changed.";

function refusesClient(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.code !== "sign_in_failed") return false;
  return (error.body as { refusal?: unknown } | null)?.refusal === CLIENT;
}

export function useReconnect({ connection, problem, from = null }: ToReconnect) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const at = { params: { path: { connection_id: connection } } };

  /** What fixes this problem, done or opened. False when a sign-in doesn't. */
  const fix = async (what: Problem | null): Promise<boolean> => {
    if (what === CLIENT) {
      // Its address looks like a way back from Google: a sign-in left elsewhere must not take it
      forgetReturn();
      await router.navigate({ href: clientGuide(connection) });
      return true;
    }
    if (what !== null && !SIGN_IN.includes(what)) return false;
    const { address } = await send((init) =>
      api.POST("/api/connections/{connection_id}/sign-in", { ...at, ...init }),
    );
    leaveFor(address, from);
    return true;
  };
  const run = async () => {
    if (await fix(problem)) return;
    const tried = await send((init) =>
      api.POST("/api/connections/{connection_id}/test", { ...at, ...init }),
    );
    const found = tried.value.problem?.problem;
    if (!found) setSaid(READING);
    else if (!(await fix(found))) setSaid(SAME);
    await queryClient.invalidateQueries({ queryKey: ["week"] });
    await queryClient.invalidateQueries({ queryKey: ["connections"] });
  };
  const reconnect = async () => {
    setBusy(true);
    setSaid("");
    try {
      await run();
    } catch (error) {
      if (refusesClient(error)) await fix(CLIENT);
      else setSaid(refusalText(error, REFUSED));
    }
    setBusy(false);
  };
  return { busy, said, reconnect };
}
