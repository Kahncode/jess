// What the device keeps for when Jess can't be reached (tech §1.16), in IndexedDB: the last Inbox, the last day seen
// and the last brief and wrap, read only, the names of your projects and labels, and the answers given since that haven't gone yet, in the order they
// were given. All go when the session ends (`clearOffline`). What you added and Jess hasn't yet stays until it is sent:
// it is nowhere else (captures-kept.ts).

import type { Schemas } from "@/api/client";
import { ANSWERS, run, SAVED } from "@/lib/device-db";
import type { Names } from "@/lib/shortcuts";

const INBOX = "inbox";
const DAY = "day";
const NAMES = "names";

export interface SavedInbox {
  inbox: Schemas["Inbox"];
  /** When it was read from Jess, as ISO. */
  at: string;
}

/** The last day Today showed, whichever it was: `view.day` says. */
export interface SavedDay {
  view: Schemas["DayView"];
  /** When it was read from Jess, as ISO. */
  at: string;
}

/** An answer waiting to be sent, with the idempotency key it goes with every time. */
export interface QueuedAnswer {
  /** The idempotency key: the same on every try, so it applies once. */
  key: string;
  /** When it was given, in ms since the epoch: the queue goes in this order. */
  at: number;
  decisionId: string;
  /** The version of the card answered: one that changed since refuses it. */
  version: number;
  answer: Schemas["Answer"];
  /** What was answered, in words: "Urgent". */
  label: string;
}

export async function saveInbox(saved: SavedInbox): Promise<void> {
  await run([SAVED], "readwrite", (t) => t.objectStore(SAVED).put(saved, INBOX));
}

export async function loadInbox(): Promise<SavedInbox | undefined> {
  return (await run([SAVED], "readonly", (t) => t.objectStore(SAVED).get(INBOX))) as
    SavedInbox | undefined;
}

export async function saveDay(saved: SavedDay): Promise<void> {
  await run([SAVED], "readwrite", (t) => t.objectStore(SAVED).put(saved, DAY));
}

export async function loadDay(): Promise<SavedDay | undefined> {
  return (await run([SAVED], "readonly", (t) => t.objectStore(SAVED).get(DAY))) as
    SavedDay | undefined;
}

/** The last run of the brief or the wrap; null once there is none. */
export async function saveShown(which: string, last: Schemas["RoutineRunView"] | null) {
  await run([SAVED], "readwrite", (t) => t.objectStore(SAVED).put(last, which));
}

export async function loadShown(which: string) {
  return (await run([SAVED], "readonly", (t) => t.objectStore(SAVED).get(which))) as
    Schemas["RoutineRunView"] | null | undefined;
}

/** Your projects and labels, for the suggestions while you type. */
export async function saveNames(names: Names): Promise<void> {
  await run([SAVED], "readwrite", (t) => t.objectStore(SAVED).put(names, NAMES));
}

export async function loadNames(): Promise<Names | undefined> {
  return (await run([SAVED], "readonly", (t) => t.objectStore(SAVED).get(NAMES))) as
    Names | undefined;
}

export async function queueAnswer(answer: QueuedAnswer): Promise<void> {
  await run([ANSWERS], "readwrite", (t) => t.objectStore(ANSWERS).put(answer));
}

/** The answers waiting, oldest first. */
export async function queuedAnswers(): Promise<QueuedAnswer[]> {
  const all = (await run([ANSWERS], "readonly", (t) => t.objectStore(ANSWERS).getAll())) ?? [];
  return (all as QueuedAnswer[]).sort((a, b) => a.at - b.at);
}

export async function unqueueAnswer(key: string): Promise<void> {
  await run([ANSWERS], "readwrite", (t) => t.objectStore(ANSWERS).delete(key));
}

/** Forget everything kept for offline: the session ended. */
export async function clearOffline(): Promise<void> {
  await run([SAVED, ANSWERS], "readwrite", (t) => {
    t.objectStore(SAVED).clear();
    return t.objectStore(ANSWERS).clear();
  });
}
