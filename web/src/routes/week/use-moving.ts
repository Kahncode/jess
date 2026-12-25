// Moving a block, and letting a replan move it again (features §7, D84). It shows at its new time at once, and goes back
// with the reason when it is refused, as when Google doesn't take it. Nothing else moves.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";

import { api, ApiError } from "@/api/client";
import { type Problem, WHY } from "@/routes/settings/account-words";
import { useFormat } from "@/shell/format";
import { useSay, useWrite } from "@/shell/undo-context";
import type { Block } from "./data";
import { dayName } from "./words";

interface Moved {
  starts_at: string;
  ends_at: string;
}

export interface Refused {
  block: string;
  text: string;
}

const CODES: Record<string, string> = {
  no_jess_calendar:
    "The calendar I write your plan in is gone, so nothing can move. Set it up in Settings, Connections.",
  calendar_unread: "I can't read your calendars just now.",
  not_found: "This block isn't there any more.",
  updating: "I'm updating, so nothing can move until I'm back.",
};

/** Why it wasn't moved: Google's own reason when it has one. */
export function whyRefused(error: unknown): string {
  if (!(error instanceof ApiError)) return "I can't be reached just now.";
  if (error.code !== "calendar_write_failed")
    return CODES[error.code ?? ""] ?? "That didn't go through.";
  const { reason, problem } = error.body as {
    reason?: string;
    problem?: { problem?: Problem } | null;
  };
  if (problem?.problem && problem.problem in WHY)
    return `Google didn't take the change. ${WHY[problem.problem]}`;
  if (reason === "changed") return "It was changed in Google meanwhile.";
  return "Google didn't take the change.";
}

const path = (block: Block) => ({ params: { path: { block_id: block.id } } });

/** Why a block wasn't moved or unpinned: said once, and kept for its pane. */
function useRefusals() {
  const format = useFormat();
  const say = useSay();
  const [refused, setRefused] = useState<Refused | null>(null);
  const when = (at: string) => `${dayName(format, format.dayKey(at))} ${format.time(at)}`;
  return {
    when,
    refused,
    clear: () => {
      setRefused(null);
    },
    refuse: (block: Block, verb: "move" | "unpin", error: unknown) => {
      const back =
        verb === "move" && block.starts_at ? ` It's back on ${when(block.starts_at)}.` : "";
      const text = `I couldn't ${verb} "${block.title}". ${whyRefused(error)}${back}`;
      setRefused({ block: block.id, text });
      say(text);
    },
  };
}

/** The blocks on their way, by id, each where you put it before Jess has answered. */
function usePending() {
  const [pending, setPending] = useState<Readonly<Record<string, Moved>>>({});
  const placed = useMemo(
    () => (blocks: readonly Block[]) =>
      blocks.map((block) => {
        const to = pending[block.id];
        return to ? { ...block, ...to, on_date: null, pinned: true } : block;
      }),
    [pending],
  );
  return {
    placed,
    put: (id: string, to: Moved) => {
      setPending((now) => ({ ...now, [id]: to }));
    },
    /** Unless it moved again meanwhile. */
    settle: (id: string, to: Moved) => {
      setPending((now) =>
        now[id] === to
          ? Object.fromEntries(Object.entries(now).filter(([each]) => each !== id))
          : now,
      );
    },
  };
}

export function useMoving() {
  const queryClient = useQueryClient();
  const write = useWrite();
  const { when, refused, clear, refuse } = useRefusals();
  const { placed, put, settle } = usePending();
  const last = useRef<Promise<unknown>>(Promise.resolve());
  const reread = () => queryClient.invalidateQueries({ queryKey: ["week"] });

  /** To this moment, as long as it is. */
  const move = async (block: Block, starts: Date) => {
    if (!block.starts_at || !block.ends_at) return;
    const lasts = Date.parse(block.ends_at) - Date.parse(block.starts_at);
    const ends = new Date(starts.getTime() + lasts);
    const to: Moved = { starts_at: starts.toISOString(), ends_at: ends.toISOString() };
    clear();
    put(block.id, to);
    // One after the other: a second move never goes over what the first says
    const sent = last.current.then(() =>
      write(
        (init) => api.POST("/api/blocks/{block_id}/move", { ...path(block), body: to, ...init }),
        () => `Moved "${block.title}" to ${when(to.starts_at)}`,
      ),
    );
    last.current = sent.catch(() => undefined);
    try {
      await sent;
      await reread();
    } catch (error) {
      refuse(block, "move", error);
    }
    settle(block.id, to);
  };

  const unpin = async (block: Block) => {
    clear();
    try {
      await write(
        (init) => api.POST("/api/blocks/{block_id}/unpin", { ...path(block), ...init }),
        () => `Unpinned "${block.title}". The next replan may move it`,
      );
      await reread();
    } catch (error) {
      refuse(block, "unpin", error);
    }
  };
  return { move, unpin, refused, placed };
}

export type MovingBlocks = ReturnType<typeof useMoving>;
