// Splitting a big task (features §3): Jess writes its steps and adds them under it at once; the line says how many,
// with Undo.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, send } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { useSay, useUndo } from "@/shell/undo-context";
import type { Detail } from "../data";
import { OPEN } from "../statuses";

const POLL_MS = 1500;
const FAILED = "I couldn't split it. Try again.";
const REFUSED: Record<string, string> = {
  not_to_split: "I can only split an open task or project that doesn't repeat.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

export interface Split {
  /** Being split now. */
  busy: boolean;
  /** Why it wasn't, the last time. */
  failed: string | null;
  start: (id: string) => void;
}

export const canSplit = (item: Detail) =>
  (item.preset === "task" || item.preset === "project") &&
  OPEN.includes(item.status) &&
  item.state === "active" &&
  !item.repeat.series;

const pause = () =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, POLL_MS);
  });

/** Start it, and wait for how it ended. */
async function split(id: string) {
  const { run_id } = await send((init) =>
    api.POST("/api/items/{item_id}/split", { params: { path: { item_id: id } }, ...init }),
  );
  const params = { path: { item_id: id, run_id } };
  for (;;) {
    const progress = dataOf(await api.GET("/api/items/{item_id}/split/{run_id}", { params }));
    if (progress.done) return progress;
    await pause();
  }
}

export function useSplit(): Split {
  const say = useSay();
  const undo = useUndo();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const run = async (id: string) => {
    setBusy(true);
    setFailed(null);
    try {
      const { change_set_id: made, said } = await split(id);
      if (made) say(said ?? "Added its tasks", () => void undo(made));
      else setFailed(said ?? FAILED);
      void queryClient.invalidateQueries({ queryKey: ["items"] });
      void queryClient.invalidateQueries({ queryKey: ["item"] });
    } catch (error) {
      setFailed(refusalText(error, REFUSED));
    } finally {
      setBusy(false);
    }
  };
  return { busy, failed, start: (id) => void run(id) };
}
