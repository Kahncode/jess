// The Inbox's cards (features §9b): Jess's open cards by when they are needed, live, less those answered on this device
// that Jess hasn't dropped yet, plus those whose answer came back refused. The last Inbox read is kept on the device,
// and shown read only when Jess can't be reached (tech §1.16).

import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useSyncExternalStore } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { loadInbox, saveInbox } from "@/lib/offline";
import { beginRead, type Refusal, useAnswers } from "@/shell/answers-context";
import { liveQuery } from "@/shell/live";

export type Card = Schemas["DecisionView"];
export type Group = keyof Schemas["Inbox"];

/** The card asking before an update installs (tech §1.10). */
export function isUpdate(card: Card): boolean {
  return card.kind === "updates.install";
}

/** The card that stays until the recovery kit is saved (jess/commands/secrets/recovery_kit.py). */
export function isKit(card: Card): boolean {
  return card.kind === "recovery_kit.save";
}

/** The card that proposes deleting old backups in the bucket (jess/commands/backups/cleanup.py). */
export function isCleanup(card: Card): boolean {
  return card.kind === "backups.delete_old";
}

/** The card of the backups' copy to the bucket that keeps failing (jess/commands/backups/off_site.py). */
export function isBackupFailure(card: Card): boolean {
  return card.matter_key.startsWith("runs.failed:backups.off_site:");
}

/** The card of a monthly restore test that failed (jess/commands/backups/restore_test.py). */
export function isRestoreTest(card: Card): boolean {
  return card.kind === "backups.restore_test";
}

/** The card of an account that worked and can't be read any more (jess/commands/connections/incidents.py). */
export function isEnded(card: Card): boolean {
  return card.kind === "connections.ended";
}

/** A card about an account: it can't be read, or its sign-in ends soon. A key of no account has nothing beside it. */
export function isAccount(card: Card): boolean {
  return isEnded(card) || card.beside?.kind === "connection";
}

/** The card asking your yes to something Jess would do outside (jess/commands/effects/approving.py). */
export function isEffect(card: Card): boolean {
  return card.kind === "effects.approve";
}

/** The card of a text that seems to give Jess orders (jess/commands/injection/warning.py). */
export function isInjection(card: Card): boolean {
  return card.beside?.kind === "injection";
}

/** The card of a script that 3 tries didn't mend (jess/commands/repairs/cards.py). */
export function isStuck(card: Card): boolean {
  return card.kind === "scripts.stuck";
}

/** The card of an effect Jess can't tell the end of (jess/commands/effects/uncertain.py). */
export function isUncertain(card: Card): boolean {
  return card.kind === "effects.uncertain";
}

/** A card about what you added (jess/commands/captures/asking.py): Later leaves it in the Inbox, under No rush. */
export function isCapture(card: Card): boolean {
  return card.beside?.kind === "capture" || card.kind.startsWith("captures.");
}

/** The card for what was found in outside material, to keep or skip (jess/commands/captures/asking.py). */
export function isFound(card: Card): boolean {
  return card.kind === "captures.proposals" && card.beside?.kind === "capture";
}

/** The weekly review, from its time until it is done or skipped (jess/commands/reviews/card.py). */
export function isWeeklyReview(card: Card): boolean {
  return card.kind === "reviews.weekly";
}

export const GROUPS: readonly { id: Group; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "this_week", label: "This week" },
  { id: "no_rush", label: "No rush" },
];

export interface InboxRead {
  inbox: Schemas["Inbox"];
  /** When Jess gave it, as ISO. */
  at: string;
  /** Read from the device: Jess couldn't be reached. */
  saved: boolean;
  /** Which read this is, counting up as each begins: a card answered after that may still be in it. */
  read: number;
}

async function readInbox(): Promise<InboxRead> {
  const read = beginRead();
  let inbox: Schemas["Inbox"];
  try {
    inbox = dataOf(await api.GET("/api/decisions"));
  } catch (error) {
    // A refusal is shown as it is; only a server out of reach falls back to what the device kept
    if (!(error instanceof TypeError)) throw error;
    const saved = await loadInbox().catch(() => undefined);
    if (!saved) throw error;
    return { ...saved, saved: true, read };
  }
  const at = new Date().toISOString();
  await saveInbox({ inbox, at }).catch(() => undefined);
  return { inbox, at, saved: false, read };
}

export const inboxQuery = {
  ...liveQuery({
    queryKey: ["inbox"],
    queryFn: readInbox,
    // The last two: what a part of an import would add now, and what it still asks
    tables: ["decisions", "mail_corrections", "import_things", "import_questions"],
  }),
  // Also offline: it then reads what the device kept
  networkMode: "always",
} as const;

export interface Shown {
  card: Card;
  group: Group;
  /** Why the answer given here was refused, when it was. */
  refusal?: Refusal | undefined;
  /** Closed since, and back only to say why: it can't be answered. */
  closed?: boolean | undefined;
}

/** Whether a card was answered on this device since the read it is in began: `read` is that read's number. */
export function isAnswered(card: Card, read: number, answers: ReturnType<typeof useAnswers>) {
  return (
    answers.queued.some((entry) => entry.decisionId === card.id) ||
    (answers.sentAt[card.id] ?? -1) >= read
  );
}

/** The cards to show, in order, in their groups. */
function shownCards(read: InboxRead | undefined, answers: ReturnType<typeof useAnswers>): Shown[] {
  const hidden = (card: Card) => isAnswered(card, read?.read ?? 0, answers);
  const open = GROUPS.flatMap(({ id }) =>
    (read?.inbox[id] ?? []).map((card): Shown => ({ card, group: id })),
  );
  const ids = new Set(open.map(({ card }) => card.id));
  // A refused card Jess no longer lists comes back at the top, to say why
  const closed = Object.entries(answers.refused).flatMap(([id, refusal]): Shown[] =>
    refusal.card !== null && !ids.has(id)
      ? [{ card: refusal.card, group: "today", refusal, closed: true }]
      : [],
  );
  const refusedOpen = open.map((shown) => ({ ...shown, refusal: answers.refused[shown.card.id] }));
  return [...closed, ...refusedOpen].filter(
    (shown) => shown.closed === true || !hidden(shown.card),
  );
}

/** The Inbox: its cards in order, and how it was read. */
export function useInbox() {
  const query = useQuery(inboxQuery);
  const answers = useAnswers();
  const { data } = query;
  const cards = useMemo(() => shownCards(data, answers), [data, answers]);
  // Jess answered: what waits can go
  const { retry } = answers;
  useEffect(() => {
    if (data && !data.saved) retry();
  }, [data, retry]);
  return { query, cards };
}

/** How many cards wait for an answer: the Inbox tab's count. */
export function useInboxCount(): number {
  return useInbox().cards.filter((shown) => !shown.closed).length;
}

function subscribeOnline(listener: () => void) {
  window.addEventListener("online", listener);
  window.addEventListener("offline", listener);
  return () => {
    window.removeEventListener("online", listener);
    window.removeEventListener("offline", listener);
  };
}

/** Whether the device says it is online. */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine);
}
