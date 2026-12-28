// The Inbox after a notification (features §22): "Less of this" on a card that interrupted you, and why there is no card
// when the one it opens was settled meanwhile.

import { queryOptions, useQuery } from "@tanstack/react-query";

import { api, dataOf } from "@/api/client";
import { Button } from "@/components/button";
import type { Card } from "@/routes/inbox/data";
import { titleOf } from "@/routes/inbox/mail-words";
import { useLess } from "@/shell/less";
import { liveQuery } from "@/shell/live";

const toldOfQuery = (id: string) =>
  liveQuery({
    queryKey: ["notifications", "card", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/notifications", { params: { query: { decision_id: id } } })),
    // What was sent is in Activity: its change set
    tables: ["change_sets"],
  });

/** Offered once the card interrupted you, until you said it. */
export function LessOfThis({ id }: { id: string }) {
  const { data = [] } = useQuery(toldOfQuery(id));
  const less = useLess();
  const told = data.find(({ state, can_less }) => state === "sent" && can_less);
  if (!told) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="small muted">I interrupted you for this.</span>
      <Button action="less" small onClick={() => void less([told.id])}>
        Less of this
      </Button>
    </div>
  );
}

const SETTLED: Partial<Record<Card["state"], string>> = {
  answered: "was answered already",
  dismissed: "was dismissed already",
  expired: "expired",
};

/** The card asked for as it was then: asked once, so answering it here says nothing. */
const askedForQuery = (id: string) =>
  queryOptions({
    queryKey: ["decision", id],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/decisions/{decision_id}", { params: { path: { decision_id: id } } }),
      ),
    staleTime: Infinity,
    gcTime: 0,
  });

/** The card the address asks for isn't open any more. */
export function NothingLeft({ id }: { id: string }) {
  const { data } = useQuery(askedForQuery(id));
  const how = data && SETTLED[data.state];
  if (!how) return null;
  return (
    <p className="inbox-settled" role="status">
      “{titleOf(data)}” {how}.
    </p>
  );
}
