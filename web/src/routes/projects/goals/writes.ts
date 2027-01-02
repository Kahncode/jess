// What changes a goal's number: a reading of yours, and how it is measured. Each with Undo; the page has the new number
// once a write is done.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api } from "@/api/client";
import { readAgain } from "@/shell/live";
import { type Call, useWrite, type Written } from "@/shell/undo-context";
import type { NewMeasure } from "./data";

export function useGoalWrites() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const send = async <T extends Written>(call: Call<T>) => {
      await write(call);
      await readAgain(queryClient, ["goal"], ["goals"]);
    };
    const path = (id: string) => ({ params: { path: { item_id: id } } });
    return {
      /** `at`: when it was so; now without it. */
      addReading: (id: string, value: number, at: string | null) =>
        send((init) =>
          api.POST("/api/goals/{item_id}/readings", { ...path(id), body: { value, at }, ...init }),
        ),
      setMeasure: (id: string, body: NewMeasure) =>
        send((init) => api.PUT("/api/goals/{item_id}/measure", { ...path(id), body, ...init })),
      /** Back to the work done on its tasks. */
      removeMeasure: (id: string) =>
        send((init) => api.DELETE("/api/goals/{item_id}/measure", { ...path(id), ...init })),
    };
  }, [write, queryClient]);
}
