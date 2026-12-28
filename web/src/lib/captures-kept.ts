// What you added, on the device until Jess has it (tech §1.16): each is written here with its id before it is sent, by
// the app or by its service worker, and leaves once the server has it. Signing out doesn't forget it: it is nowhere else.

import { CAPTURES, PIECES, run } from "@/lib/device-db";
import type { Priority } from "@/lib/shortcuts";

/** What you set beside a line. */
export interface Beside {
  spaceId: string | null;
  projectId: string | null;
  labelIds: string[];
  priority: Priority | null;
}

/** A recording said to Jess rather than added: its text goes to a chat. */
export interface ForChat {
  /** null: it starts one. */
  chatId: string | null;
  itemIds: string[];
  /** The idempotency key of the message, so it is said once. */
  key: string;
}

interface Kept {
  /** Also its idempotency key. Ids count up, so they are in the order things were added. */
  id: string;
  /** When it was added, in ms since the epoch. */
  at: number;
  /** Jess refused it for good, with this code: it isn't sent again. */
  refused?: string;
}

export interface KeptText extends Kept {
  kind: "text";
  source: "typed" | "pasted" | "shared";
  text: string;
  beside?: Beside;
}

export interface KeptPicture extends Kept {
  kind: "picture";
  source: "picture" | "shared";
  mediaType: string;
  content: ArrayBuffer;
}

export interface KeptRecording extends Kept {
  kind: "recording";
  mediaType: string;
  /** How long it is, in ms. */
  length: number;
  /** `open` while you speak, or cut by the app closing; `ready` to go; `sent`: only its text for a chat is awaited. */
  state: "open" | "ready" | "sent";
  readFirst: boolean;
  chat: ForChat | null;
}

// The most Jess can be set to take (sources.max_file_mb, jess/settings.py). It says itself when it takes less, but stops
// listening to a body far over this, which looks like a lost connection: a larger file must never be sent
export const MOST_FILE_BYTES = 200 * 1024 * 1024;

/** A file of any kind. What is in it is a piece of its own, so that reading the list never reads files. */
export interface KeptFile extends Kept {
  kind: "file";
  name: string;
  size: number;
  spaceId: string | null;
}

export type KeptCapture = KeptText | KeptPicture | KeptRecording | KeptFile;

let last = 0;

/** A new id, a UUIDv7, and its time, always after the one before. */
export function newId(): { id: string; at: number } {
  last = Math.max(Date.now(), last + 1);
  const bytes = crypto.getRandomValues(new Uint8Array(10));
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  const time = last.toString(16).padStart(12, "0");
  const variant = (8 + ((bytes[2] ?? 0) & 3)).toString(16);
  const id = [
    time.slice(0, 8),
    time.slice(8),
    `7${hex.slice(0, 3)}`,
    `${variant}${hex.slice(5, 8)}`,
    hex.slice(8, 20),
  ].join("-");
  return { id, at: last };
}

// Every page open and the service worker hear of a change of the others
const channel = "BroadcastChannel" in globalThis ? new BroadcastChannel("jess-captures") : null;
// In Node, for the tests: a channel left open would keep the process alive
(channel as { unref?: () => void } | null)?.unref?.();
const listeners = new Set<() => void>();
channel?.addEventListener("message", () => {
  for (const listener of listeners) listener();
});

function changed() {
  for (const listener of listeners) listener();
  channel?.postMessage("changed");
}

/** Hear when something was added, sent or removed, here or elsewhere on the device. */
export function onKeptChange(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** All that is on the device, the oldest first. */
export async function keptCaptures(): Promise<KeptCapture[]> {
  const all = await run([CAPTURES], "readonly", (t) => t.objectStore(CAPTURES).getAll());
  return (all ?? []) as KeptCapture[];
}

export async function keep(...captures: KeptCapture[]): Promise<void> {
  await run([CAPTURES], "readwrite", (t) => {
    for (const capture of captures) t.objectStore(CAPTURES).put(capture);
    return undefined;
  });
  changed();
}

const piecesOf = (id: string) => IDBKeyRange.bound([id, 0], [id, Infinity]);

/** Change what is still there: one deleted meanwhile stays deleted. */
export async function changeKept(
  id: string,
  change: Partial<KeptRecording> | { refused: string },
): Promise<void> {
  await run([CAPTURES], "readwrite", (t) => {
    const store = t.objectStore(CAPTURES);
    const read = store.get(id);
    read.onsuccess = () => {
      if (read.result) store.put({ ...(read.result as KeptCapture), ...change });
    };
    return undefined;
  });
  changed();
}

export async function forgetKept(id: string): Promise<void> {
  await run([CAPTURES, PIECES], "readwrite", (t) => {
    t.objectStore(PIECES).delete(piecesOf(id));
    t.objectStore(CAPTURES).delete(id);
    return undefined;
  });
  changed();
}

/** One more piece of a recording, with its length so far: written together. */
export async function keepPiece(
  recording: KeptRecording,
  number: number,
  piece: ArrayBuffer,
): Promise<void> {
  await run([CAPTURES, PIECES], "readwrite", (t) => {
    t.objectStore(CAPTURES).put(recording);
    t.objectStore(PIECES).put(piece, [recording.id, number]);
    return undefined;
  });
  changed();
}

/** A file with what is in it: written together. */
export async function keepFile(file: KeptFile, content: ArrayBuffer): Promise<void> {
  await run([CAPTURES, PIECES], "readwrite", (t) => {
    t.objectStore(CAPTURES).put(file);
    t.objectStore(PIECES).put(content, [file.id, 0]);
    return undefined;
  });
  changed();
}

/** A recording or a file whole, from its pieces. */
export async function contentOf(id: string): Promise<Uint8Array<ArrayBuffer>> {
  const pieces = ((await run([PIECES], "readonly", (t) =>
    t.objectStore(PIECES).getAll(piecesOf(id)),
  )) ?? []) as ArrayBuffer[];
  // A file: never held twice
  const [only] = pieces;
  if (only && pieces.length === 1) return new Uint8Array(only);
  const whole = new Uint8Array(pieces.reduce((sum, piece) => sum + piece.byteLength, 0));
  let at = 0;
  for (const piece of pieces) {
    whole.set(new Uint8Array(piece), at);
    at += piece.byteLength;
  }
  return whole;
}

/** The server has a recording said to a chat: only its text is awaited. */
export async function forgetSound(id: string): Promise<void> {
  await run([PIECES], "readwrite", (t) => {
    t.objectStore(PIECES).delete(piecesOf(id));
    return undefined;
  });
  await changeKept(id, { state: "sent" });
}
