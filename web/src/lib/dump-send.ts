// Sending what you bring from elsewhere (tech §4.8), a piece at a time, from this tab and whatever screen it shows: how
// much of a file is there is what Jess holds, so one cut off goes on from there. Once all of it is read, Jess is asked to
// go through it. A tab closed meanwhile forgets the files: the chat then asks for them again.

import { useSyncExternalStore } from "react";

import { api, ApiError, dataOf, type Schemas, send } from "@/api/client";
import { CSRF_HEADER, IDEMPOTENCY_HEADER } from "@/lib/api";
import { noteAnswer } from "@/lib/updating";
import { sendBytes } from "@/lib/upload";

// Small enough that a cut loses little, and a phone can hold it
const PIECE_BYTES = 8 * 1024 * 1024;
const AGAIN_MS = 5000;
const READ_YET_MS = 2000;
// The most Jess takes at once (DumpLimits, jess/parsing/unpacking.py)
export const MOST_DUMP_BYTES = 1024 ** 3;
export const MOST_DUMP_FILES = 50_000;

export interface Sending {
  /** How much of all of it is there, 0 to 1. */
  share: number;
  /** Jess can't be reached: it goes on by itself. */
  cut: boolean;
}

const going = new Map<string, Sending>();
const listeners = new Set<() => void>();

function note(importId: string, now: Sending | null) {
  if (now) going.set(importId, now);
  else going.delete(importId);
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** How far this tab is with it; null when it isn't sending it. */
export function useSending(importId: string): Sending | null {
  return useSyncExternalStore(subscribe, () => going.get(importId) ?? null);
}

const pause = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });

/** Until the device is online again, or a moment: some cuts tell nothing. */
function untilBack(): Promise<void> {
  return new Promise((resolve) => {
    const done = () => {
      clearTimeout(timer);
      window.removeEventListener("online", done);
      resolve();
    };
    const timer = setTimeout(done, AGAIN_MS);
    window.addEventListener("online", done);
  });
}

type There = Schemas["FileView"];
const at = (importId: string) => ({ params: { path: { import_id: importId } } });

/** One piece: how much of the file is there after it; null when Jess couldn't be reached, or is updating. */
async function sendPiece(
  importId: string,
  { number }: There,
  file: File,
  offset: number,
  onShare: (share: number) => void,
): Promise<number | null> {
  const content = await file.slice(offset, offset + PIECE_BYTES).arrayBuffer();
  const headers = {
    "Content-Type": "application/octet-stream",
    [CSRF_HEADER]: "1",
    [IDEMPOTENCY_HEADER]: crypto.randomUUID(),
  };
  const address = `/api/imports/${importId}/files/${String(number)}?offset=${String(offset)}`;
  let answer: Response;
  try {
    answer = await sendBytes("PUT", address, headers, content, onShare);
  } catch (error) {
    if (error instanceof TypeError) return null;
    throw error;
  }
  noteAnswer(answer);
  if (answer.ok) return offset + content.byteLength;
  const body = (await answer.json().catch(() => null)) as Record<string, unknown> | null;
  // The last answer was lost: Jess says where the file stops
  if (body?.error === "wrong_offset" && typeof body.received === "number") return body.received;
  // The last answer of all was lost: Jess has every file, and reads them
  if (body?.error === "not_uploading") return file.size;
  if (answer.status >= 500) return null;
  throw new ApiError(answer.status, typeof body?.error === "string" ? body.error : null, body);
}

async function sendAll(importId: string, pairs: readonly [There, File][]): Promise<void> {
  const total = pairs.reduce((sum, [, file]) => sum + file.size, 0);
  let before = 0;
  for (const [there, file] of pairs) {
    let received = there.received;
    const tell = (more: number, cut = false) => {
      note(importId, { share: (before + received + more) / total, cut });
    };
    while (received < file.size) {
      const left = Math.min(PIECE_BYTES, file.size - received);
      tell(0);
      const now = await sendPiece(importId, there, file, received, (share) => {
        tell(share * left);
      });
      if (now === null) {
        tell(0, true);
        await untilBack();
      } else received = now;
    }
    before += file.size;
  }
}

/** Once Jess has read it, go through it: what it finds and about what it costs is said in the chat. */
async function goOnceRead(importId: string): Promise<void> {
  for (;;) {
    const { state, going: under } = dataOf(await api.GET("/api/imports/{import_id}", at(importId)));
    if (state === "ready" && under === null) {
      const body = { do: "start" as const };
      await send((init) =>
        api.POST("/api/imports/{import_id}/going", { ...at(importId), body, ...init }),
      );
    }
    if (state !== "reading") return;
    await pause(READ_YET_MS);
  }
}

/** The path of a file in the folder it was added with, or its name. */
export const pathOf = (file: File) => file.webkitRelativePath || file.name;

/** The file for each that Jess waits for, by its name, or by its size when only one has it; null: one is missing. */
export function pairedWith(
  waited: readonly There[],
  files: readonly File[],
): [There, File][] | null {
  const pairs = waited.map((there): [There, File] | null => {
    const same = files.filter(({ size }) => size === there.size_bytes);
    const file = same.find((each) => pathOf(each) === there.name) ?? (same.length === 1 && same[0]);
    return file ? [there, file] : null;
  });
  return pairs.includes(null) ? null : (pairs as [There, File][]);
}

/** Send these, from where each stops. Rejects when Jess refuses them, or a file can't be read any more. */
export async function sendDump(importId: string, pairs: readonly [There, File][]): Promise<void> {
  if (going.has(importId)) return;
  note(importId, { share: 0, cut: false });
  try {
    await sendAll(importId, pairs);
    // Kept until Jess has read it, so that the chat never asks again for what just arrived
    note(importId, { share: 1, cut: false });
    // It can still be started from the chat when this fails
    await goOnceRead(importId).catch(() => undefined);
  } finally {
    note(importId, null);
  }
}
