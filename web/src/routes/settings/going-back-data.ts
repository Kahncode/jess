// Going back to an earlier time, and undoing it (tech §2.8, D76): the question for your passkey, its answer, then the wait
// while the server does it. Jess stops meanwhile, so what it did is asked for until it is back.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { passkeyAnswer } from "@/lib/passkeys";
import { backupsQuery } from "@/routes/settings/backups-data";
import { refusalText } from "@/routes/settings/data";

export type Change = Schemas["Change"];

const LOOK_AGAIN_MS = 5000;
// The restore of a large database, from a slow bucket
const LONGER_THAN_USUAL_MS = 30 * 60_000;

/** The address of a page of Backups: what to confirm. */
export const goBackAddress = (at: Date) =>
  `/settings/backups?open=go-back&at=${encodeURIComponent(at.toISOString())}`;
export const UNDO_ADDRESS = "/settings/backups?open=undo";

const NO_PASSKEY = "No passkey answered, so nothing changed.";
const REFUSED = {
  no_such_moment: "I have no backup that goes back to then. Pick another time.",
  nothing_to_undo: "What you left is no longer on this server, so this can't be undone.",
  no_confirming_passkey:
    "None of your passkeys can confirm this yet. Run sudo jess setup-code on your server, then sign in with a code to create one that can.",
  passkey_refused: "That passkey can't confirm this, so nothing changed. Try again.",
  secrets_unavailable: "My vault doesn't answer, so nothing changed. Try again.",
  vault_cannot_open: "I can't open my vault, so nothing changed.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

/** The minute the field starts at, and its bounds, as a `datetime-local` field has them: in the device's time zone. */
export function fieldValue(at: Date): string {
  const local = new Date(at.getTime() - at.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

/** Why there is no going back to this time, or null when there is. */
export function whyNot(at: Date, earliest: string, now: Date = new Date()): string | null {
  if (Number.isNaN(at.getTime())) return "Pick a day and a time.";
  if (at.getTime() < new Date(earliest).getTime()) return "I have no backup from before then.";
  return at.getTime() > now.getTime() ? "That time isn't here yet." : null;
}

interface Asked {
  id: string;
  since: number;
}

/** What the server did of what you confirmed: null until it says. */
function useResult(asked: Asked | null) {
  const { data, dataUpdatedAt, errorUpdatedAt } = useQuery({
    ...backupsQuery,
    refetchInterval: asked ? LOOK_AGAIN_MS : backupsQuery.refetchInterval,
  });
  const last = data?.going_back.last;
  const result = asked && last?.id === asked.id ? last : null;
  const lookedAt = Math.max(dataUpdatedAt, errorUpdatedAt);
  return {
    result,
    late: asked !== null && !result && lookedAt - asked.since > LONGER_THAN_USUAL_MS,
  };
}

export function useGoingBack() {
  const queryClient = useQueryClient();
  const [asked, setAsked] = useState<Asked | null>(null);
  const [refused, setRefused] = useState("");
  const [busy, setBusy] = useState(false);
  const { result, late } = useResult(asked);
  const confirm = async (change: Change) => {
    setBusy(true);
    setRefused("");
    setAsked(null);
    try {
      const { value: question } = await send((init) =>
        api.POST("/api/backups/going-back", { body: change, ...init }),
      );
      const credential = await passkeyAnswer(question.options);
      if (!credential) {
        setRefused(NO_PASSKEY);
        return;
      }
      const at = { params: { path: { question_id: question.id } }, body: { credential } };
      await send((init) => api.POST("/api/backups/going-back/{question_id}", { ...at, ...init }));
      setAsked({ id: question.id, since: Date.now() });
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    } finally {
      setBusy(false);
    }
  };
  return {
    confirm,
    busy,
    late,
    waiting: asked !== null && !result,
    done: result?.outcome === "done",
    refused:
      result?.outcome === "failed"
        ? `It didn't work, and nothing changed: ${result.reason ?? "Activity says more"}.`
        : refused,
    /** Everything on screen was read from the database that was left. */
    readAgain: () => queryClient.invalidateQueries(),
  };
}
