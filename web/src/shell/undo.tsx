// The undo line (D53, tech §2.7): what the last action did, with Undo, at the bottom. It and its key act on the last
// action only; anything older is undone from its Activity entry. Every write of a screen goes through `useWrite`
// (shell/undo-context.ts), which shows what it did here.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { UndoLine } from "@/components/undo-line";
import { useShortcut } from "@/shell/shortcut-registry";
import { type Call, UndoContext, type Written } from "@/shell/undo-context";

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
  // What Undo undoes; null once there is nothing to undo
  changeSetId: string | null;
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

/** Holds the last action and shows its line. */
export function UndoProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [line, setLine] = useLine();
  const write = useCallback(
    async <T extends Written>(call: Call<T>) => {
      const written = await send(call);
      if (written.change_set_id && written.summary)
        setLine({ text: written.summary, changeSetId: written.change_set_id });
      return written;
    },
    [setLine],
  );

  const undo = useCallback(
    async (changeSetId: string) => {
      try {
        const done = await send((init) =>
          api.POST("/api/activity/{change_set_id}/undo", {
            params: { path: { change_set_id: changeSetId } },
            ...init,
          }),
        );
        setLine({ text: done.summary ?? "Undone", changeSetId: null });
      } catch (error) {
        setLine({ text: refusal(error), changeSetId: null });
      }
      // Activity shows it at once, also when the live stream is down
      void queryClient.invalidateQueries({ queryKey: ["activity"] });
    },
    [queryClient, setLine],
  );

  const last = line?.changeSetId ?? null;
  const undoLast = useCallback(() => {
    if (last) void undo(last);
  }, [last, undo]);
  useShortcut("undo", undoLast, last !== null);

  const value = useMemo(() => ({ write, undo }), [write, undo]);
  return (
    <UndoContext value={value}>
      {children}
      {line && (
        <div className="undo-dock">
          <UndoLine text={line.text} onUndo={last ? undoLast : undefined} />
        </div>
      )}
    </UndoContext>
  );
}
