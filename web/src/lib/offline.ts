// What the device keeps for when Jess can't be reached (tech §1.16), in IndexedDB: the last Inbox and the last day seen,
// read only, and the answers given since that haven't gone yet, in the order they were given. All go when the session
// ends (`clearOffline`), so nothing of the user's is left on a device that signed out.

import type { Schemas } from "@/api/client";

const NAME = "jess";
const SAVED = "saved";
const ANSWERS = "answers";
const INBOX = "inbox";
const DAY = "day";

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

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(NAME, 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(SAVED);
      request.result.createObjectStore(ANSWERS, { keyPath: "key" });
    };
    request.onsuccess = () => {
      resolve(request.result);
    };
    request.onerror = () => {
      reject(request.error ?? new Error("IndexedDB didn't open"));
    };
  });
}

/** One transaction: `work` makes its requests; resolves with the last one's result once it is written. */
async function run<T>(
  stores: string[],
  mode: IDBTransactionMode,
  work: (transaction: IDBTransaction) => IDBRequest<T> | undefined,
): Promise<T | undefined> {
  const db = await open();
  try {
    return await new Promise<T | undefined>((resolve, reject) => {
      const transaction = db.transaction(stores, mode);
      const request = work(transaction);
      transaction.oncomplete = () => {
        resolve(request?.result);
      };
      transaction.onerror = transaction.onabort = () => {
        reject(transaction.error ?? new Error("IndexedDB refused the change"));
      };
    });
  } finally {
    db.close();
  }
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
