// Sending what a part's form holds, one at a time, and why it was refused.

import { useState } from "react";

import { refusal } from "./writes";

export function useSending() {
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async (what: () => Promise<void> | void) => {
    if (busy) return;
    setRefused("");
    setBusy(true);
    try {
      await what();
    } catch (error) {
      setRefused(refusal(error));
      setBusy(false);
    }
  };
  return { refused, setRefused, busy, send };
}
