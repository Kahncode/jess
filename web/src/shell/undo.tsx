// The undo line (D53, tech §2.7): what the last action did, with Undo, at the bottom. It and its key act on the last
// action only; anything older is undone from its Activity entry. Every write of a screen goes through `useWrite`
// (shell/undo-context.ts), which shows what it did here.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

import { api, ApiError, send } from "@/api/client";
import { UndoLine } from "@/components/undo-line";
import { useShortcut } from "@/shell/shortcut-registry";
import { type Call, UndoContext, UndoSlotContext, type Written } from "@/shell/undo-context";

// How long the line stays
const LINE_MS = 10_000;

const REFUSED: Record<string, string> = {
  changed_since: "This changed since, so it can't be undone.",
  already_undone: "This was already undone.",
  conflicts: "Something written since depends on this, so it can't be undone.",
  updating: "I'm updating, so nothing can be undone until I'm back.",
};
const FAILED = "I couldn't undo this. Try again from Activity.";

interface Line {
  text: string;
  // What Undo does; null once there is nothing to undo
  undo: (() => void) | null;
}

function refusal(error: unknown): string {
  return error instanceof ApiError ? (REFUSED[error.code ?? ""] ?? FAILED) : FAILED;
}

/** The line shown, which goes after a while: the change stays undoable from Activity. */
function useLine() {
  const [line, setLine] = useState<Line | null>(null);
  useEffect(() => {
    if (!line) return;
    const timer = setTimeout(() => {
      setLine(null);
    }, LINE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [line]);
  return [line, setLine] as const;
}

/** Undo a change by its Activity entry: the line then says what happened. */
function useUndoChange(setLine: (line: Line | null) => void) {
  const queryClient = useQueryClient();
  return useCallback(
    async (changeSetId: string) => {
      try {
        const done = await send((init) =>
          api.POST("/api/activity/{change_set_id}/undo", {
            params: { path: { change_set_id: changeSetId } },
            ...init,
          }),
        );
        setLine({ text: done.summary ?? "Undone", undo: null });
      } catch (error) {
        setLine({ text: refusal(error), undo: null });
      }
      // What it reopened or put back shows at once, also when the live stream is down
      void queryClient.invalidateQueries({ queryKey: ["activity"] });
      void queryClient.invalidateQueries({ queryKey: ["inbox"] });
    },
    [queryClient, setLine],
  );
}

/** Holds the last action and shows its line: in the screen's place for it, if it has one, else at the bottom. */
export function UndoProvider({ children }: { children: ReactNode }) {
  const [line, setLine] = useLine();
  const [slot, setSlot] = useState<HTMLElement | null>(null);
  const undo = useUndoChange(setLine);
  const say = useCallback(
    (text: string, onUndo?: () => void) => {
      const undoIt = () => {
        setLine(null);
        onUndo?.();
      };
      setLine({ text, undo: onUndo ? undoIt : null });
    },
    [setLine],
  );
  const write = useCallback(
    async <T extends Written>(call: Call<T>, said?: (written: T) => string) => {
      const written = await send(call);
      const changeSetId = written.change_set_id;
      const text = said ? said(written) : written.summary;
      if (changeSetId && text) setLine({ text, undo: () => void undo(changeSetId) });
      return written;
    },
    [setLine, undo],
  );

  const undoLast = line?.undo ?? null;
  useShortcut("undo", () => undoLast?.(), undoLast !== null);

  const value = useMemo(() => ({ write, undo, say }), [write, undo, say]);
  const shown = line && <UndoLine text={line.text} onUndo={undoLast ?? undefined} />;
  return (
    <UndoContext value={value}>
      <UndoSlotContext value={setSlot}>{children}</UndoSlotContext>
      {shown && (slot ? createPortal(shown, slot) : <div className="undo-dock">{shown}</div>)}
    </UndoContext>
  );
}
