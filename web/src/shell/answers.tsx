// Answers to decision cards (features §9b, tech §1.16). An answer counts on the tap: it is kept in IndexedDB with its
// idempotency key and the card's version, then sent. What Jess can't take now (offline, or updating) waits there and
// goes in order once it can, also after the app was closed and opened again; Undo before that takes it out of the
// queue. Jess refuses an answer to a card that changed or expired since: the card comes back, with why.

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";

import { type QueuedAnswer, queueAnswer, queuedAnswers, unqueueAnswer } from "@/lib/offline";
import { useUpdating } from "@/lib/updating";
import { type Answers, AnswersContext, lastRead, type Refusal } from "@/shell/answers-context";
import { deliver, type Delivered } from "@/shell/answers-send";
import { useDone, useSay } from "@/shell/undo-context";

const ignore = () => undefined;

/** How long after the tap the chat an answer opens is still shown at once: later, it waits in Chats. */
const STILL_HERE_MS = 10_000;

/** What each answer runs when Undo takes it back, by its key: known until the app is closed. */
type PutBacks = Map<string, () => void>;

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

/** After a yes with the tick set. */
const afterOf = ({ answer }: QueuedAnswer) =>
  answer.template === "approve" && answer.dont_ask_again
    ? "Next time I'll just tell you."
    : undefined;

/** What follows from an answer that went: the line with Undo, or the card back with why. */
function useSettle(putBacks: PutBacks) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const say = useSay();
  const line = useDone();
  const [sentAt, setSentAt] = useState<Readonly<Record<string, number>>>({});
  const [refused, setRefused] = useState<Readonly<Record<string, Refusal>>>({});
  const settle = useCallback(
    (entry: QueuedAnswer, done: Delivered) => {
      const onUndone = putBacks.get(entry.key);
      putBacks.delete(entry.key);
      if (done.kind === "sent") {
        // An Inbox read begun until now may still have the card: it shows again from the next read on
        const read = lastRead();
        if (done.open) void queryClient.invalidateQueries({ queryKey: ["inbox"] });
        else setSentAt((all) => ({ ...all, [entry.decisionId]: read }));
        const { changeSetId, summary, title, heldUntil, chatId } = done;
        void queryClient.invalidateQueries({ queryKey: ["chat"] });
        if (!changeSetId) say(summary);
        else if (heldUntil === null) line({ text: summary, changeSetId, onUndone });
        else line({ text: title, after: afterOf(entry), changeSetId, heldUntil, onUndone });
        if (chatId && Date.now() - entry.at < STILL_HERE_MS)
          void router.navigate({ to: "/chats", search: { open: chatId } });
        return;
      }
      if (done.kind === "refused")
        setRefused((all) => ({
          ...all,
          [entry.decisionId]: { because: done.because, card: done.card },
        }));
      for (const key of ["inbox", "chat"]) void queryClient.invalidateQueries({ queryKey: [key] });
    },
    [line, putBacks, queryClient, router, say],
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
  putBacks: PutBacks,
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
      if (onPutBack) putBacks.set(entry.key, onPutBack);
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
    [clear, flush, putBacks, ref, remove, say, set],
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
  const [putBacks] = useState<PutBacks>(() => new Map());
  const { sentAt, refused, setRefused, settle } = useSettle(putBacks);
  const flush = useFlush(queue, settle, onSignedOut);
  const forget = useCallback(
    (cardId: string) => {
      setRefused((all) => without(all, cardId));
    },
    [setRefused],
  );
  const answer = useGive(queue, flush, forget, putBacks);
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
