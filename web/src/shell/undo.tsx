// The undo line (D53, tech §2.7): what the last action did, with Undo, at the bottom. It and its key act on the last
// action only; anything older is undone from its Activity entry. Every write of a screen goes through `useWrite`
// (shell/undo-context.ts), which shows what it did here. What leaves Jess waits ten seconds after a yes: the line counts
// them down, also after a reload.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

import { api, ApiError, send } from "@/api/client";
import { UndoLine } from "@/components/undo-line";
import { useShortcut } from "@/shell/shortcut-registry";
import {
  type Call,
  type Said,
  UndoContext,
  UndoSlotContext,
  type Written,
} from "@/shell/undo-context";
import { keepLine, keptLine } from "@/lib/undo-line-kept";

// How long the line stays
const LINE_MS = 10_000;
const SECOND_MS = 1000;

const REFUSED: Record<string, string> = {
  changed_since: "This changed since, so it can't be undone.",
  already_undone: "This was already undone.",
  conflicts: "Something written since depends on this, so it can't be undone.",
  updating: "I'm updating, so nothing can be undone until I'm back.",
};
const LEFT = "It's done already, so it can't be undone.";
const FAILED = "I couldn't undo this. Try again from Activity.";

interface Line {
  text: string;
  after?: string | undefined;
  /** When it goes, in ms since the epoch. */
  until: number;
  /** What it says waits until then, so it counts down. */
  held: boolean;
  /** Undone by its Activity entry… */
  changeSetId?: string | undefined;
  onUndone?: (() => void) | undefined;
  /** …or by the screen itself. Neither: there is nothing to undo. */
  onUndo?: (() => void) | undefined;
}

const plain = (text: string, onUndo?: () => void): Line => ({
  text,
  onUndo,
  until: Date.now() + LINE_MS,
  held: false,
});

function refusal(error: unknown, held: boolean): string {
  if (!(error instanceof ApiError)) return FAILED;
  if (held && error.code === "changed_since") return LEFT;
  return REFUSED[error.code ?? ""] ?? FAILED;
}

/** The line shown, which goes after a while: the change stays undoable from Activity. */
function useLine() {
  const [line, setLine] = useState<Line | null>(keptLine);
  useEffect(() => {
    const { changeSetId, text, after, until, held } = line ?? {};
    const kept = changeSetId && text !== undefined && until !== undefined;
    keepLine(kept ? { changeSetId, text, after, until, held: held === true } : null);
    if (until === undefined) return;
    const timer = setTimeout(
      () => {
        setLine(null);
      },
      Math.max(0, until - Date.now()),
    );
    return () => {
      clearTimeout(timer);
    };
  }, [line]);
  return [line, setLine] as const;
}

/** The whole seconds left until then, counted down; undefined when nothing waits. */
function useSecondsLeft(until: number | undefined): number | undefined {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (until === undefined) return;
    const tick = () => {
      setNow(Date.now());
    };
    const timer = setInterval(tick, SECOND_MS);
    return () => {
      clearInterval(timer);
    };
  }, [until]);
  if (until === undefined) return undefined;
  // `now` may be of before this line
  const left = Math.ceil((until - now) / SECOND_MS);
  return Math.min(LINE_MS / SECOND_MS, Math.max(1, left));
}

/** Undo a change by its Activity entry: the line then says what happened. */
function useUndoChange(setLine: (line: Line | null) => void) {
  const queryClient = useQueryClient();
  return useCallback(
    async (changeSetId: string, held = false) => {
      let undone = true;
      try {
        const done = await send((init) =>
          api.POST("/api/activity/{change_set_id}/undo", {
            params: { path: { change_set_id: changeSetId } },
            ...init,
          }),
        );
        setLine(plain(done.summary ?? "Undone"));
      } catch (error) {
        undone = false;
        setLine(plain(refusal(error, held)));
      }
      // What it reopened or put back shows at once, also when the live stream is down
      for (const key of ["activity", "inbox", "chat", "brain", "library"])
        void queryClient.invalidateQueries({ queryKey: [key] });
      return undone;
    },
    [queryClient, setLine],
  );
}

type UndoChange = ReturnType<typeof useUndoChange>;

/** What Undo does on the line; null when it has nothing to undo. */
function undoOf(line: Line | null, undo: UndoChange, setLine: (line: null) => void) {
  if (!line) return null;
  const { changeSetId, held, onUndone, onUndo } = line;
  if (changeSetId)
    return () => {
      void undo(changeSetId, held).then((undone) => {
        if (undone) onUndone?.();
      });
    };
  if (!onUndo) return null;
  return () => {
    setLine(null);
    onUndo();
  };
}

/** Holds the last action and shows its line: in the screen's place for it, if it has one, else at the bottom. */
export function UndoProvider({ children }: { children: ReactNode }) {
  const [line, setLine] = useLine();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const undoChange = useUndoChange(setLine);
  const seconds = useSecondsLeft(line?.held ? line.until : undefined);
  const value = useMemo(() => {
    const done = ({ heldUntil, ...said }: Said) => {
      const until = heldUntil ?? Date.now() + LINE_MS;
      setLine({ ...said, until, held: heldUntil !== undefined });
    };
    const say = (text: string, onUndo?: () => void) => {
      setLine(plain(text, onUndo));
    };
    const write = async <T extends Written>(call: Call<T>, said?: (written: T) => string) => {
      const written = await send(call);
      const changeSetId = written.change_set_id;
      const text = said ? said(written) : written.summary;
      if (changeSetId && text) done({ text, changeSetId });
      return written;
    };
    return { write, undo: (changeSetId: string) => undoChange(changeSetId), say, done };
  }, [setLine, undoChange]);

  const undoLast = undoOf(line, undoChange, setLine);
  useShortcut("undo", () => undoLast?.(), undoLast !== null);

  const shown = line && (
    <UndoLine
      text={line.text}
      seconds={seconds}
      after={line.after}
      onUndo={undoLast ?? undefined}
    />
  );
  return (
    <UndoContext value={value}>
      <UndoSlotContext value={setSlot}>{children}</UndoSlotContext>
      {shown && (slot ? createPortal(shown, slot) : <div className="undo-dock">{shown}</div>)}
    </UndoContext>
  );
}
