// The card that proposes deleting old backups near the limit you set (daily-1-recovery.js; tech §2.8): what sits
// beside it, and Change it, which has Jess ask again to keep more. Changing it deletes nothing.

import { type SubmitEvent, useState } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Warning } from "@/components/surfaces";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { refusalText } from "@/routes/settings/data";
import { useFormat } from "@/shell/format";
import { useWrite } from "@/shell/undo-context";

const KEPT = [
  { id: "1", label: "1 month" },
  { id: "2", label: "2 months" },
  { id: "3", label: "3 months" },
  { id: "6", label: "6 months" },
  { id: "12", label: "1 year" },
];
const REFUSED = {
  nothing_to_delete: "No backup is older than that, so there would be nothing to delete.",
  stale_decision: "This card changed since you opened it. Try again.",
  secrets_unavailable: "My vault doesn't answer, so nothing changed. Try again.",
  no_answer: "Your bucket doesn't answer, so nothing changed. Try again.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

/** How much to keep: once changed, the card comes back with what that deletes, for its own yes. */
export function ChangeKept({ card }: { card: Card }) {
  const write = useWrite();
  const asked = String(besideOf(card, "cleanup")?.months ?? 1);
  const [kept, setKept] = useState(asked);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: SubmitEvent) => {
    event.preventDefault();
    if (busy || kept === asked) return;
    setBusy(true);
    setRefused("");
    const body = { version: card.version, months: Number(kept) };
    const params = { path: { decision_id: card.id } };
    const label = KEPT.find(({ id }) => id === kept)?.label ?? "";
    try {
      await write(
        async (init) =>
          api.POST("/api/backups/cleanup/{decision_id}/keep", { params, body, ...init }),
        () => `The card now keeps ${label}. Nothing is deleted yet.`,
      );
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="grid justify-items-start gap-2" onSubmit={(event) => void submit(event)}>
      <span className="label">How much should I keep?</span>
      <Segmented label="How much should I keep?" segments={KEPT} value={kept} onChange={setKept} />
      <Button type="submit" variant="primary" action="edit" disabled={busy || kept === asked}>
        Change it
      </Button>
      {refused && <Warning>{refused}</Warning>}
    </form>
  );
}

/** Beside the card open, when it is about old backups: why it asks, and what it never deletes. */
export function CleanupAside({ card }: { card: Card }) {
  const format = useFormat();
  const beside = besideOf(card, "cleanup");
  if (!beside) return null;
  return (
    <aside className="inbox-aside">
      <Part title="Why">
        <Facts
          rows={[
            ["Limit you set", format.size(beside.limit_gb * 1e9)],
            ["Grows by", `About ${format.size(beside.weekly_bytes)} a week`],
          ]}
        />
      </Part>
      <Part title="Not deleted">
        <p className="muted">
          Backups from the last 30 days: the lock rule of your bucket keeps them.
        </p>
      </Part>
    </aside>
  );
}
