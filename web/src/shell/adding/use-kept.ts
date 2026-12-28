// What the device keeps, followed, and sent when it can go: when the app opens, when something is added, when the
// network or Jess is back, when the app is looked at again, and every few seconds while Jess can't be reached.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { keep, type KeptCapture, keepFile, keptCaptures, onKeptChange } from "@/lib/captures-kept";
import { askForSync, sendKept, type Why } from "@/lib/captures-send";
import { beingRecorded } from "@/lib/recorder";
import { useUpdating } from "@/lib/updating";

const AGAIN_MS = 5_000;
const ignore = () => undefined;

export interface OnDevice {
  kept: readonly KeptCapture[];
  /** Whether the device was read yet. */
  read: boolean;
  /** Write one on the device, a file with its content. Rejects when it can't be. */
  save: (capture: KeptCapture, content?: ArrayBuffer) => Promise<void>;
  /** The list read again. */
  refresh: () => Promise<void>;
  why: Why | null;
  send: () => void;
}

/** The list, read again at each change; null until it was read once. `read` resolves once the list has what is there. */
function useList() {
  const [kept, setKept] = useState<readonly KeptCapture[] | null>(null);
  const reads = useRef(0);
  const read = useCallback(async () => {
    const mine = ++reads.current;
    const [all, live] = await Promise.all([keptCaptures(), beingRecorded()]);
    // Only the last read begun counts
    if (mine === reads.current) setKept(all.filter(({ id }) => !live.has(id)));
  }, []);
  useEffect(() => {
    const follow = () => void read().catch(ignore);
    follow();
    return onKeptChange(follow);
  }, [read]);
  return { kept, read };
}

/** What was just added, until the list has it: a line never looks sent before it is. */
function useJustAdded(read: () => Promise<void>) {
  const [adding, setAdding] = useState<readonly KeptCapture[]>([]);
  const save = useCallback(
    async (capture: KeptCapture, content?: ArrayBuffer) => {
      setAdding((all) => [...all, capture]);
      try {
        if (capture.kind === "file" && content) await keepFile(capture, content);
        else await keep(capture);
        await read();
      } finally {
        setAdding((all) => all.filter(({ id }) => id !== capture.id));
      }
    },
    [read],
  );
  return { adding, save };
}

export function useKept(onSignedOut: () => void): OnDevice {
  const { kept, read } = useList();
  const { adding, save } = useJustAdded(read);
  const updating = useUpdating();
  const [why, setWhy] = useState<Why | null>(null);
  const signedOut = useRef(onSignedOut);
  useEffect(() => {
    signedOut.current = onSignedOut;
  });
  const send = useCallback(() => {
    void sendKept()
      .then((waits) => {
        setWhy(waits);
        if (waits === "signed-out") signedOut.current();
        else if (waits) void askForSync().catch(ignore);
      })
      .catch(ignore);
  }, []);
  useEffect(() => {
    if (!updating) send();
  }, [updating, send]);
  useEffect(() => {
    const seen = () => {
      if (document.visibilityState === "visible") send();
    };
    window.addEventListener("online", send);
    document.addEventListener("visibilitychange", seen);
    return () => {
      document.removeEventListener("visibilitychange", seen);
      window.removeEventListener("online", send);
    };
  }, [send]);
  useEffect(() => {
    if (why !== "unreachable" && why !== "updating") return;
    const timer = setInterval(send, AGAIN_MS);
    return () => {
      clearInterval(timer);
    };
  }, [why, send]);
  const all = useMemo(() => {
    const listed = kept ?? [];
    const known = new Set(listed.map(({ id }) => id));
    return [...listed, ...adding.filter(({ id }) => !known.has(id))];
  }, [kept, adding]);
  return { kept: all, read: kept !== null, save, refresh: read, why, send };
}
