// Settling what didn't fit (features §7, D86), one task at a time: each way out is a write with its undo. A settled task
// keeps its place in the list, saying what was done, while the list shows.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, send } from "@/api/client";
import { useItemWrites } from "@/routes/projects/writes";
import { length } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { useSay, useUndo, useWrite } from "@/shell/undo-context";
import { type LeftOut, planQuery, whenEnded } from "./data";
import { endedText, pressText, shortWhen } from "./words";

export type Way =
  | { kind: "next_week" }
  | { kind: "drop" }
  | { kind: "allow"; rule: string; at: string }
  | { kind: "length"; minutes: number };

interface Settled {
  said: string;
  changeSetId: string | null;
}

/** A task held in its place: being settled or undone (`done` is null), or settled. */
interface Held {
  left: LeftOut;
  at: number;
  done: Settled | null;
}

export interface Row {
  left: LeftOut;
  busy: boolean;
  done: Settled | null;
  problem: string | undefined;
}

/** A run that ended with nothing written: said in the row. */
class NotPlacedError extends Error {}

/** Each way out: what it did, and the change its Undo undoes. */
function useWays() {
  const format = useFormat();
  const queryClient = useQueryClient();
  const write = useWrite();
  const items = useItemWrites();
  const say = useSay();
  const undo = useUndo();
  const allow = async ({ item_id, title }: LeftOut, rule: string, at: string) => {
    const body = { item_id, rule_id: rule, starts_at: at };
    const started = await send((init) => api.POST("/api/plan/exceptions", { body, ...init }));
    const run = await whenEnded(queryClient, started.id);
    if (run.status !== "planned") throw new NotPlacedError(endedText(run));
    const said = `Planned ${shortWhen(format, at)}, this once`;
    const change = run.change_set_id;
    say(`"${title}": ${said.toLowerCase()}`, change ? () => void undo(change) : undefined);
    return { said, changeSetId: change };
  };
  return async (left: LeftOut, way: Way): Promise<Settled> => {
    const { item_id: id, title } = left;
    switch (way.kind) {
      case "allow":
        return allow(left, way.rule, way.at);
      case "next_week": {
        const done = await write(
          (init) =>
            api.POST("/api/plan/items/{item_id}/next-week", {
              params: { path: { item_id: id } },
              ...init,
            }),
          () => `Moved "${title}" to next week`,
        );
        return { said: "Moved to next week", changeSetId: done.change_set_id };
      }
      case "drop":
        return { said: "Dropped", changeSetId: (await items.drop(id)).change_set_id };
      case "length": {
        const done = await items.change(id, { estimate_min: way.minutes });
        const said = `Takes ${length(way.minutes)}. The next replan plans it`;
        return { said, changeSetId: done.change_set_id };
      }
    }
  };
}

type Kept = Readonly<Record<string, Held>>;

/** What still doesn't fit, with what was settled here back in its place. */
function rowsOf(live: readonly LeftOut[], held: Kept, problems: Readonly<Record<string, string>>) {
  const here = new Set(live.map(({ item_id }) => item_id));
  const rows = live.map((left): Row => {
    const kept = held[left.item_id];
    const busy = kept?.done === null;
    return { left, busy, done: null, problem: problems[left.item_id] };
  });
  const gone = Object.values(held).filter(({ left }) => !here.has(left.item_id));
  for (const { left, at, done } of gone.sort((a, b) => a.at - b.at))
    rows.splice(at, 0, { left, busy: done === null, done, problem: undefined });
  return rows;
}

const without = <T>(all: Readonly<Record<string, T>>, id: string) =>
  Object.fromEntries(Object.entries(all).filter(([key]) => key !== id));

/** `itemId`: that task alone. */
export function useSettling(itemId?: string) {
  const queryClient = useQueryClient();
  const { data } = useQuery(planQuery);
  const undo = useUndo();
  const take = useWays();
  const [held, setHeld] = useState<Kept>({});
  const [problems, setProblems] = useState<Readonly<Record<string, string>>>({});

  // From the cache itself: a write that just refetched it is drawn before the query tells its own news
  const plan = queryClient.getQueryData(planQuery.queryKey) ?? data;
  const live = (plan?.did_not_fit ?? []).filter((each) => !itemId || each.item_id === itemId);
  // Back in the list after it was settled: undone elsewhere, or left out again
  const back = live.find(({ item_id }) => held[item_id]?.done);
  if (back) setHeld(without(held, back.item_id));

  const rows = rowsOf(live, held, problems);
  const refresh = () => queryClient.invalidateQueries({ queryKey: planQuery.queryKey });
  const settle = async (left: LeftOut, way: Way) => {
    const id = left.item_id;
    const at = rows.findIndex((row) => row.left.item_id === id);
    setProblems((now) => without(now, id));
    setHeld((now) => ({ ...now, [id]: { left, at, done: null } }));
    try {
      const done = await take(left, way);
      await refresh();
      setHeld((now) => ({ ...now, [id]: { left, at, done } }));
    } catch (error) {
      const problem = error instanceof NotPlacedError ? error.message : pressText(error);
      setHeld((now) => without(now, id));
      setProblems((now) => ({ ...now, [id]: problem }));
      void refresh();
    }
  };
  const unsettle = async ({ left, done }: Row) => {
    const id = left.item_id;
    if (!done?.changeSetId) return;
    setHeld((now) => {
      const kept = now[id];
      return kept ? { ...now, [id]: { ...kept, done: null } } : now;
    });
    await undo(done.changeSetId);
    await refresh();
    setHeld((now) => without(now, id));
  };
  return { rows, known: plan !== undefined, count: live.length, settle, unsettle };
}
