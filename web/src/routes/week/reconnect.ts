// Reconnect, in one tap (features §18b): a new sign-in at Google when that is what is missing, else the account is read
// again now. Nothing that was read is deleted either way.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { refusalText } from "@/routes/settings/data";
import type { Problem, Unread } from "./words";

const SIGN_IN: readonly Problem[] = ["not_signed_in", "sign_in_ended", "permission_missing"];
const REFUSED = {
  sign_in_failed: "Google refused to start a sign-in. Check its app's client ID and secret.",
  secrets_unavailable: "My vault doesn't answer, so I can't sign in. Try again.",
  vault_cannot_open: "I can't open my vault, so I can't sign in.",
  updating: "I'm updating, back shortly. Try again then.",
};
const READING = "I'm reading it again. This goes away once it works.";
const SAME = "I tried again just now, and nothing changed.";

export function useReconnect(unread: Unread) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const at = { params: { path: { connection_id: unread.connection } } };

  const signIn = async () => {
    const { address } = await send((init) =>
      api.POST("/api/connections/{connection_id}/sign-in", { ...at, ...init }),
    );
    leaveFor(address, null);
  };
  const run = async () => {
    if (SIGN_IN.includes(unread.problem)) {
      await signIn();
      return;
    }
    const tried = await send((init) =>
      api.POST("/api/connections/{connection_id}/test", { ...at, ...init }),
    );
    const problem = tried.value.problem?.problem;
    if (problem && SIGN_IN.includes(problem)) await signIn();
    else setSaid(problem ? SAME : READING);
    await queryClient.invalidateQueries({ queryKey: ["week"] });
  };
  const reconnect = async () => {
    setBusy(true);
    setSaid("");
    try {
      await run();
    } catch (error) {
      setSaid(refusalText(error, REFUSED));
    }
    setBusy(false);
  };
  return { busy, said, reconnect };
}
