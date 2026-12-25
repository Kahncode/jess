// Answers to decision cards (features §9b, tech §1.16). An answer counts on the tap: it is kept in IndexedDB with its
// idempotency key and the card's version, then sent. What Jess can't take now (offline, or updating) waits there and
// goes in order once it can, also after the app was closed and opened again; Undo before that takes it out of the
// queue. Jess refuses an answer to a card that changed or expired since: the card comes back, with why.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { type QueuedAnswer, queueAnswer, queuedAnswers, unqueueAnswer } from "@/lib/offline";
import { useUpdating } from "@/lib/updating";
import { type Answers, AnswersContext, type Refusal } from "@/shell/answers-context";
import { deliver, type Delivered } from "@/shell/answers-send";
import { useSay, useUndo } from "@/shell/undo-context";

const ignore = () => undefined;

function without<T>(record: Readonly<Record<string, T>>, key: string): Record<string, T> {
  return Object.fromEntries(Object.entries(record).filter(([id]) => id !== key));
}

/** The queue, in state for the screens and in a ref for the loop that sends it. */
function useQueue() {
  const [queued, setQueued] = useState<readonly QueuedAnswer[]>([]);
  const ref = useRef<readonly QueuedAnswer[]>([]);
  const set = useCallback((next: readonly QueuedAnswer[]) => {
    ref.current = next;
    setQueued(next);
  }, []);
  const remove = useCallback(
    (key: string) => {
      set(ref.current.filter((entry) => entry.key !== key));
      void unqueueAnswer(key).catch(ignore);
    },
    [set],
  );
  return { queued, ref, set, remove };
}

/** What follows from an answer that went: the line with Undo, or the card back with why. */
function useSettle() {
  const queryClient = useQueryClient();
  const say = useSay();
  const undo = useUndo();
  const [sentAt, setSentAt] = useState<Readonly<Record<string, number>>>({});
  const [refused, setRefused] = useState<Readonly<Record<string, Refusal>>>({});
  const settle = useCallback(
    (entry: QueuedAnswer, done: Delivered) => {
      if (done.kind === "sent") {
        // The Inbox read until now still has the card: it shows again from the next read on
        const read = queryClient.getQueryData<{ read?: number }>(["inbox"])?.read ?? 0;
        if (done.open) void queryClient.invalidateQueries({ queryKey: ["inbox"] });
        else setSentAt((all) => ({ ...all, [entry.decisionId]: read }));
        const changeSetId = done.changeSetId;
        say(done.summary, changeSetId ? () => void undo(changeSetId) : undefined);
        return;
      }
      if (done.kind === "refused")
        setRefused((all) => ({
          ...all,
          [entry.decisionId]: { because: done.because, card: done.card },
        }));
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
    [queryClient, say, undo],
  );
  return { sentAt, refused, setRefused, settle };
}

type Queue = ReturnType<typeof useQueue>;

/** Sends what waits, oldest first, one at a time; stops at the first that has to wait. */
function useFlush(
  { ref, remove }: Queue,
  settle: (entry: QueuedAnswer, done: Delivered) => void,
  onSignedOut: () => void,
) {
  const running = useRef<Promise<void> | null>(null);
  return useCallback((): Promise<void> => {
    if (running.current) return running.current;
    if (!ref.current.length || !navigator.onLine) return Promise.resolve();
    running.current = (async () => {
      try {
        for (let entry = ref.current[0]; entry; entry = ref.current[0]) {
          const done = await deliver(entry);
          if (done.kind === "wait") return;
          if (done.kind === "signed-out") {
            onSignedOut();
            return;
          }
          remove(entry.key);
          settle(entry, done);
        }
      } finally {
        running.current = null;
      }
    })();
    return running.current;
  }, [onSignedOut, ref, remove, settle]);
}

/** Sends again when the device is back online, and when Jess is back from an update. */
function useRetries(flush: () => Promise<void>) {
  const updating = useUpdating();
  useEffect(() => {
    const online = () => void flush();
    window.addEventListener("online", online);
    return () => {
      window.removeEventListener("online", online);
    };
  }, [flush]);
  useEffect(() => {
    if (!updating) void flush();
  }, [updating, flush]);
}

/** An answer: kept on the device first, then sent; if it can't go yet, the line says so, and Undo takes it back. */
function useGive(
  { ref, set, remove }: Queue,
  flush: () => Promise<void>,
  clear: (id: string) => void,
) {
  const say = useSay();
  return useCallback<Answers["answer"]>(
    (card, value, label, onPutBack) => {
      const entry: QueuedAnswer = {
        key: crypto.randomUUID(),
        at: Date.now(),
        decisionId: card.id,
        version: card.version,
        answer: value,
        label,
      };
      clear(card.id);
      set([...ref.current, entry]);
      void (async () => {
        await queueAnswer(entry).catch(ignore);
        await flush();
        if (!ref.current.includes(entry)) return;
        say(`Saved here: ${label}. Not sent yet.`, () => {
          remove(entry.key);
          onPutBack?.();
        });
      })();
    },
    [clear, flush, ref, remove, say, set],
  );
}

export function AnswersProvider({
  onSignedOut,
  children,
}: {
  /** An answer found the session ended. */
  onSignedOut: () => void;
  children: ReactNode;
}) {
  const queue = useQueue();
  const { sentAt, refused, setRefused, settle } = useSettle();
  const flush = useFlush(queue, settle, onSignedOut);
  const forget = useCallback(
    (cardId: string) => {
      setRefused((all) => without(all, cardId));
    },
    [setRefused],
  );
  const answer = useGive(queue, flush, forget);
  useSavedQueue(queue.ref, queue.set, flush);
  useRetries(flush);

  const { queued } = queue;
  const value = useMemo<Answers>(
    () => ({ queued, sentAt, refused, answer, forget, retry: () => void flush() }),
    [queued, sentAt, refused, answer, forget, flush],
  );
  return <AnswersContext value={value}>{children}</AnswersContext>;
}

/** On opening: what waited on the device since last time, then sent. */
function useSavedQueue(
  ref: { current: readonly QueuedAnswer[] },
  set: (next: readonly QueuedAnswer[]) => void,
  flush: () => Promise<void>,
) {
  const loaded = useRef(false);
  useEffect(() => {
    if (loaded.current) return;
    loaded.current = true;
    void queuedAnswers()
      .then((saved) => {
        const known = new Set(ref.current.map((entry) => entry.key));
        set([...saved.filter((entry) => !known.has(entry.key)), ...ref.current]);
        return flush();
      })
      .catch(ignore);
  }, [ref, set, flush]);
}
