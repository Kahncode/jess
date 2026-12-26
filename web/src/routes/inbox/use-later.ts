// Later, on a question about what you added (features §5): it keeps its place in the Inbox, under No rush, and its task
// isn't planned until you answer.

import { useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { type Card, isCapture } from "@/routes/inbox/data";
import { useSay, useWrite } from "@/shell/undo-context";

/** Leave a card for later; undefined for one that can't be, or is already. */
export function useLater(card: Card, onLeft?: () => void): (() => void) | undefined {
  const write = useWrite();
  const say = useSay();
  const queryClient = useQueryClient();
  if (!isCapture(card) || !card.decide_by) return undefined;
  const { id, version } = card;
  return () => {
    const params = { path: { decision_id: id } };
    write(
      (init) =>
        api.POST("/api/decisions/{decision_id}/dismiss", { params, body: { version }, ...init }),
      () => "It waits in your Inbox, unplanned",
    )
      .then(onLeft, () => {
        say("I couldn't leave this for later. Try again.");
      })
      .finally(() => {
        void queryClient.invalidateQueries({ queryKey: ["inbox"] });
        void queryClient.invalidateQueries({ queryKey: ["capture"] });
      });
  };
}
