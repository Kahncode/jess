// What you do about what came of something you added: keep what was found in it, undo it all, or put one right.

import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, ApiError, type Schemas, send } from "@/api/client";
import type { WriteHeaders } from "@/lib/api";
import { type Review, reviewQuery } from "@/shell/adding/queries";
import { beginRead } from "@/shell/answers-context";
import { useSay } from "@/shell/undo-context";

type Written = Schemas["Written_ReviewView_"];
interface Init {
  headers: WriteHeaders;
}

const REFUSED: Record<string, string> = {
  changed_since:
    "You changed one of these since, so I can't undo them all at once. Change each one below.",
  conflicts: "Something added since depends on these, so I can't undo them all at once.",
  not_sorted: "This was undone already.",
  not_proposed: "This was kept or left out already. Here it is as it is now.",
  updating: "I'm updating, so nothing can change until I'm back.",
};
const FAILED = "That didn't work. Try again.";

const wordsOf = (error: unknown) =>
  (error instanceof ApiError ? REFUSED[error.code ?? ""] : undefined) ?? FAILED;

export function useReviewWrites(captureId: string) {
  const queryClient = useQueryClient();
  const say = useSay();
  const [refused, setRefused] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const path = { capture_id: captureId };

  /** One at a time; what comes back is shown at once. */
  const run = async (call: () => Promise<Written>) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setRefused(null);
    try {
      const { value, summary } = await call();
      const shown: Review = { ...value, read: beginRead() };
      queryClient.setQueryData(reviewQuery(captureId).queryKey, shown);
      if (summary) say(summary);
    } catch (error) {
      setRefused(wordsOf(error));
      await queryClient.invalidateQueries({ queryKey: reviewQuery(captureId).queryKey });
    } finally {
      running.current = false;
      setBusy(false);
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
      void queryClient.invalidateQueries({ queryKey: ["items"] });
    }
  };
  const accept = (ids: string[]) => (init: Init) =>
    api.POST("/api/captures/{capture_id}/accept", {
      params: { path },
      body: { thing_ids: ids },
      ...init,
    });
  const skip = (ids: string[] | null) => (init: Init) =>
    api.POST("/api/captures/{capture_id}/skip", {
      params: { path },
      body: { thing_ids: ids },
      ...init,
    });
  return {
    refused,
    busy,
    keep: (kept: string[], skipped: string[]) =>
      run(async () => {
        const added = await send(accept(kept));
        if (!skipped.length) return added;
        const { summary = null } = added;
        return { ...(await send(skip(skipped))), summary };
      }),
    discard: () => run(() => send(skip(null))),
    undoAll: () =>
      run(() =>
        send((init) => api.POST("/api/captures/{capture_id}/undo", { params: { path }, ...init })),
      ),
    change: (thingId: string, changes: Schemas["Changes"]) =>
      run(() =>
        send((init) =>
          api.PATCH("/api/captures/{capture_id}/things/{thing_id}", {
            params: { path: { ...path, thing_id: thingId } },
            body: changes,
            ...init,
          }),
        ),
      ),
  };
}
