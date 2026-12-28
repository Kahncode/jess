// "Less of this" (D154), on a notification shown in the app and on the card one opened: the line says what it then waits
// for, with Undo.

import { useCallback } from "react";

import { api } from "@/api/client";
import { useSay, useWrite } from "@/shell/undo-context";

/** Say it of these notifications. Whether it was taken. */
export function useLess() {
  const write = useWrite();
  const say = useSay();
  return useCallback(
    async (notifications: string[]): Promise<boolean> => {
      try {
        await write(
          (init) => api.POST("/api/notifications/less", { body: { notifications }, ...init }),
          ({ value }) => value.replace(/\.$/, ""),
        );
        return true;
      } catch {
        say("I couldn't do that. Try again.");
        return false;
      }
    },
    [write, say],
  );
}
