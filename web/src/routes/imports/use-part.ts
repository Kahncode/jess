// What you skip of a part and take back, shown at once and saved one after the other, so that the last press wins and
// Keep never overtakes one that is still on its way.

import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, send } from "@/api/client";
import { readAgain } from "@/shell/live";
import { useSay } from "@/shell/undo-context";
import { importPartQuery, type PartDetail } from "./data";

export function useSkipping(part: PartDetail | undefined, partId: string) {
  const client = useQueryClient();
  const say = useSay();
  const [pressed, setPressed] = useState<ReadonlyMap<string, boolean>>(new Map());
  const saving = useRef<Promise<void>>(Promise.resolve());
  const waiting = useRef(0);
  const failed = useRef(false);

  const save = async (id: string, skipped: boolean) => {
    const params = { path: { thing_id: id } };
    try {
      await send((init) =>
        api.PUT("/api/imports/things/{thing_id}/skipped", { params, body: { skipped }, ...init }),
      );
    } catch {
      failed.current = true;
      say("I couldn't save that. Try again.");
    }
    waiting.current -= 1;
    if (waiting.current) return;
    await readAgain(client, importPartQuery(partId).queryKey);
    // Unless another was pressed since: then that one does it
    if (!waiting.current) setPressed(new Map());
  };
  const toggle = (id: string, skipped: boolean) => {
    if (!waiting.current) failed.current = false;
    waiting.current += 1;
    setPressed((was) => new Map(was).set(id, skipped));
    saving.current = saving.current.then(() => save(id, skipped));
  };
  const out = new Set(
    (part?.things ?? [])
      .filter(({ id, outcome }) => pressed.get(id) ?? outcome !== "proposed")
      .map(({ id }) => id),
  );
  return {
    /** The ids Keep leaves out now. */
    out,
    toggle,
    /** Run once all is saved: at once when nothing is on its way, and never when some of it couldn't be. */
    onceSaved: (then: () => void) => {
      if (!waiting.current) then();
      else
        void saving.current.then(() => {
          if (!failed.current) then();
        });
    },
  };
}
