// Starting a try of a part, and following it until it ended.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { type OwnPart, triedQuery } from "./data";
import { refusal, type RoutineWrites } from "./writes";

/** One try at a time: `part` is what was tried, as it was typed then. */
export function useTry(writes: RoutineWrites) {
  const [tried, setTried] = useState<{ part: string; run: string | null } | null>(null);
  const [refused, setRefused] = useState("");
  const start = async (part: OwnPart) => {
    setRefused("");
    const key = JSON.stringify(part);
    setTried({ part: key, run: null });
    try {
      const { run_id: run } = await writes.tryPart(part);
      setTried({ part: key, run });
    } catch (error) {
      setTried(null);
      setRefused(refusal(error));
    }
  };
  const { data: result } = useQuery({
    ...triedQuery(tried?.run ?? ""),
    enabled: Boolean(tried?.run),
  });
  const working = tried !== null && (!result || result.state === "working");
  return {
    tried: tried?.part ?? null,
    result: tried?.run ? result : undefined,
    working,
    refused,
    start,
  };
}

export type Trying = ReturnType<typeof useTry>;
