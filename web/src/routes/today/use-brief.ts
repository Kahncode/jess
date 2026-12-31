// Which of the brief and the wrap Today shows (features §10): the brief over the day until you close it, then behind a
// link; the wrap in the day's place, from when it came to the end of that day.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import type { Formatter } from "@/lib/format";
import { lastRunQuery, type RoutineRun } from "@/routes/routines/runs";
import { addDays } from "@/routes/week/data";
import { useFormat } from "@/shell/format";
import { isThere } from "./routine-rows";
import type { TodayState } from "./use-today";

const CLOSED_KEY = "jess-brief-closed";
/** A day goes on until then: a wrap just after midnight is of the day before (jess/commands/briefing/evening.py). */
const DAY_STARTS = 4;

const hasSomething = (run: RoutineRun) => Boolean(run.lines?.length) || run.parts.some(isThere);

function closedRun(): string | null {
  try {
    return localStorage.getItem(CLOSED_KEY);
  } catch {
    return null;
  }
}

function keepClosed(runId: string | null) {
  try {
    if (runId === null) localStorage.removeItem(CLOSED_KEY);
    else localStorage.setItem(CLOSED_KEY, runId);
  } catch {
    // It is then closed until the page is loaded again
  }
}

/** The day a run is of: just after midnight, still the one before. */
export function dayOfRun(format: Formatter, { ran_at: at }: RoutineRun): string {
  const day = format.dayKey(at);
  return format.clock(at) < DAY_STARTS ? addDays(day, -1) : day;
}

export function useBrief({ today, offline }: TodayState) {
  const format = useFormat();
  const { data } = useQuery(lastRunQuery("brief"));
  const [closed, setClosed] = useState(closedRun);
  const run = data?.run;
  const isToday = run && format.dayKey(run.ran_at) === today;
  // Out of reach, the last one can still be read, whichever day it is of
  if (!run || !hasSomething(run) || !(isToday || offline)) return null;
  const set = (id: string | null) => {
    keepClosed(id);
    setClosed(id);
  };
  return {
    run,
    isOpen: Boolean(isToday) && closed !== run.run_id,
    opens: isToday ? "Read this morning's brief" : "Read the last brief",
    close: () => {
      set(run.run_id);
    },
    open: () => {
      set(null);
    },
  };
}

export type Brief = NonNullable<ReturnType<typeof useBrief>>;

/** The wrap while it is in the day's place; null otherwise. */
export function useWrap({ now, today }: Pick<TodayState, "now" | "today">): RoutineRun | null {
  const format = useFormat();
  const { data } = useQuery(lastRunQuery("wrap"));
  const run = data?.run;
  if (!run || format.dayKey(run.ran_at) !== today) return null;
  const late = format.clock(run.ran_at) < DAY_STARTS;
  return !late || format.clock(now) < DAY_STARTS ? run : null;
}
