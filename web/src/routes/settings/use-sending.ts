// The writes of Skills and scripts: one at a time, and the words of what was refused.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { refusalText } from "@/routes/settings/data";
import { readAgain } from "@/shell/live";

const REFUSED = {
  key_for_host: "A key you saved is for this service. Delete the key first.",
  not_found: "This changed since. Here it is as it is now.",
  draft_outdated: "What it changes was changed since, so it has to be written again.",
  edit_waits: "Your own change isn't in use yet. Mend that one first.",
  checks_failed: "It didn't pass its checks, so nothing changed.",
  library_changed: "Something else changed while I checked it. Try again.",
  no_sandbox: "I can't run its checks just now, so nothing changed. Try again.",
  updating: "I'm updating, so nothing can change until I'm back.",
};

/** One write at a time, and why one was refused. The page shows what came of it before the next. */
export function useSending() {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const send = async (call: () => Promise<unknown>) => {
    setBusy(true);
    setRefused("");
    try {
      await call();
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    await readAgain(queryClient, ["library"]);
    setBusy(false);
  };
  return { busy, refused, send };
}
