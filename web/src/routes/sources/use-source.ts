// What you do with a source: read it again, go through it, or delete it for good.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, send } from "@/api/client";

const REFUSED: Record<string, string> = {
  updating: "I'm updating, so nothing can change until I'm back.",
  not_ready: "I haven't read it yet. Try again once I have.",
};
const wordsOf = (error: unknown) =>
  (error instanceof ApiError ? REFUSED[error.code ?? ""] : undefined) ??
  "That didn't work. Try again.";

export function useSourceWrites(id: string) {
  const queryClient = useQueryClient();
  const [refused, setRefused] = useState<string | null>(null);
  const params = { path: { source_id: id } };
  /** True once it is done. */
  const run = async (call: () => Promise<unknown>) => {
    setRefused(null);
    try {
      await call();
      return true;
    } catch (error) {
      setRefused(wordsOf(error));
      return false;
    } finally {
      void queryClient.invalidateQueries({ queryKey: ["source", id] });
    }
  };
  return {
    refused,
    readAgain: () =>
      run(() => send((init) => api.POST("/api/sources/{source_id}/try", { params, ...init }))),
    goThrough: () =>
      run(() =>
        send((init) => api.POST("/api/sources/{source_id}/go-through", { params, ...init })),
      ),
    remove: () =>
      run(() => send((init) => api.DELETE("/api/sources/{source_id}", { params, ...init }))),
  };
}
