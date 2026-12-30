// One write at a time on a page of a skill or a script, and why one was refused.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { refusal } from "./words";

export function useOneWrite() {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  /** Whether it was done. */
  const run = async (write: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setRefused("");
    try {
      await write();
      return true;
    } catch (error) {
      setRefused(refusal(error));
      void queryClient.invalidateQueries({ queryKey: ["library"] });
      return false;
    } finally {
      setBusy(false);
    }
  };
  return { busy, refused, run };
}

export type OneWrite = ReturnType<typeof useOneWrite>;
