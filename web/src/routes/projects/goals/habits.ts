// The habits of a goal: what repeats for it, and how often it was done.

import type { Item } from "../data";
import type { Occurrence } from "../repeats";

// How many of its last times say how it goes
const LAST = 6;

/** A repeating task under a goal is a habit, shown here rather than among its tasks. */
export const isHabit = ({ occurrence, preset }: Pick<Item, "occurrence" | "preset">) =>
  occurrence !== null && preset === "task";

/** "Done 5 of the last 6". */
export function doneOfLast(times: readonly Occurrence[], late: (one: Occurrence) => boolean) {
  const past = times
    .filter((one) => one.status !== "open" || late(one))
    .sort((a, b) => b.due_at.localeCompare(a.due_at))
    .slice(0, LAST);
  if (!past.length) return "Not done yet";
  const done = past.filter(({ status }) => status === "done").length;
  return `Done ${String(done)} of the last ${String(past.length)}`;
}
