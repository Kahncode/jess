// What you decide about a page's facts, one write at a time, and why one was refused.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/api/client";
import type { Page } from "./data";
import { useBrainWrites } from "./writes";

const REFUSED: Record<string, string> = {
  fact_not_found: "This fact changed since. Here it is as it is now.",
  conflict_not_found: "This was answered already, or the page changed since.",
  updating: "I'm updating, so nothing can change until I'm back.",
};

export function useDeciding() {
  const writes = useBrainWrites();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  /** Whether it was done. */
  const send = async (write: Promise<Page>): Promise<boolean> => {
    setBusy(true);
    setRefused("");
    try {
      await write;
      return true;
    } catch (error) {
      const code = error instanceof ApiError ? error.code : null;
      setRefused(REFUSED[code ?? ""] ?? "I couldn't change this. Try again.");
      void queryClient.invalidateQueries({ queryKey: ["brain"] });
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, send, writes };
}
