// Start going through an import, pause it, go on, and delete its files.

import { useQueryClient } from "@tanstack/react-query";

import { api, send } from "@/api/client";
import { useSay } from "@/shell/undo-context";

export function useGoing(importId: string) {
  const client = useQueryClient();
  const say = useSay();
  return async (what: "start" | "pause" | "go_on") => {
    const params = { path: { import_id: importId } };
    try {
      await send((init) =>
        api.POST("/api/imports/{import_id}/going", { params, body: { do: what }, ...init }),
      );
    } catch {
      say(what === "pause" ? "I couldn't pause. Try again." : "I couldn't go on. Try again.");
    }
    await client.invalidateQueries({ queryKey: ["imports"] });
  };
}

/** Delete its files for good, whatever is still in them. */
export const deleteDump = (importId: string) =>
  send((init) =>
    api.DELETE("/api/imports/{import_id}/dump", {
      params: { path: { import_id: importId } },
      ...init,
    }),
  );
