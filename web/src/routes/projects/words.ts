// The words Projects writes about an item: its state, who has it, how long it takes, its progress (voice.md). Dates
// come from the formatter.

import type { Status as DotStatus } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import type { Detail, Item, NextStep } from "./data";
import { STATUSES, type Status } from "./search";

const DOTS: Partial<Record<Status, DotStatus>> = {
  in_progress: "active",
  waiting: "soon",
  done: "done",
};

export const statusWord = (status: Status) =>
  STATUSES.find((entry) => entry.id === status)?.label ?? status;

/** "Access to the cellar" reads "access to the cellar" inside a sentence; "NASA" stays. */
const inSentence = (text: string) =>
  /^\p{Lu}\p{Ll}/u.test(text) ? (text[0] ?? "").toLowerCase() + text.slice(1) : text;

/** The item's state, with its dot: "Waiting on Mr. Brandt, for access to the cellar". */
export function stateOf(item: Pick<Detail, "status" | "wait">): { dot: DotStatus; words: string } {
  const dot = DOTS[item.status] ?? "idle";
  if (item.status === "waiting" && item.wait)
    return { dot, words: `Waiting on ${item.wait.who}, for ${inSentence(item.wait.what)}` };
  return { dot, words: statusWord(item.status) };
}

/** Who has it: the person waited on while it waits. `name` is the assistant's. */
export function whoOf(item: Pick<Item, "owner" | "wait" | "status">, name: string): string {
  if (item.status === "waiting" && item.wait) return item.wait.who;
  return ownerWord(item.owner, name);
}

/** Who an item is for, the assistant called `name`. */
export function ownerWord(owner: Item["owner"], name: string): string {
  return { you: "You", jess: name, together: "Together" }[owner];
}

/** 45 min, 1 h, 2 h 30. */
export function length(minutes: number): string {
  if (minutes < 60) return `${String(minutes)} min`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${String(hours)} h ${String(rest).padStart(2, "0")}` : `${String(hours)} h`;
}

/** A date with no time, YYYY-MM-DD, as the formatter writes a day. */
export function dueDay(format: Formatter, due: string, now: Date = new Date()): string {
  return format.day(`${due}T12:00:00`, now);
}

export interface ProgressWords {
  /** Done of total, for a finite project; null for an ongoing one. */
  part: { done: number; total: number } | null;
  /** "3 of 9", or "2 done in 30 days". */
  count: string;
  /** "14 h left", if its estimates say. */
  left: string | null;
}

export function progressOf(item: Pick<Item, "progress" | "done_kind">): ProgressWords | null {
  const progress = item.progress;
  if (!progress) return null;
  if (item.done_kind === "ongoing")
    return {
      part: null,
      count: `${String(progress.done_last_30_days)} done in 30 days`,
      left: null,
    };
  const minutes = progress.estimate_total_min - progress.estimate_done_min;
  return {
    part: { done: progress.done, total: progress.total },
    count: `${String(progress.done)} of ${String(progress.total)}`,
    left: minutes > 0 ? `${length(minutes)} left` : null,
  };
}

/** "Marta", "Marta and Paul", "Marta, Paul and 2 more". */
function named(names: string[]): string {
  const [first = "", second, ...more] = names;
  if (second === undefined) return first;
  return more.length
    ? `${first}, ${second} and ${String(more.length)} more`
    : `${first} and ${second}`;
}

/** What comes after "Next:": the step and when it is planned, or why there is none. */
export function nextWords(format: Formatter, next: NextStep): { text: string; when: string } {
  const { step } = next;
  if (step) {
    const at = step.starts_at ? format.when(step.starts_at) : "";
    return { text: step.title, when: step.on_date ? dueDay(format, step.on_date) : at };
  }
  const why = {
    step: "",
    waiting: `waiting on ${named(next.waiting_on.map((wait) => wait.who))}`,
    blocked: `after ${named(next.blocked_by.map((item) => `"${item.title}"`))}`,
    set_aside: "all of it is set aside",
    none: "nothing yet",
  };
  return { text: why[next.state], when: "" };
}

const plural = (count: number, one: string) => `${String(count)} ${count === 1 ? one : `${one}s`}`;

/** On a project's page: "3 of 9 tasks done, 14 h left", and the backlog growing. */
export function progressLine(item: Pick<Item, "progress" | "done_kind">): {
  text: string;
  note: string | null;
} | null {
  const words = progressOf(item);
  const progress = item.progress;
  if (!words || !progress) return null;
  const text = words.part
    ? `${words.count} ${words.part.total === 1 ? "task" : "tasks"} done${words.left ? `, ${words.left}` : ""}`
    : words.count;
  const grew = item.done_kind === "finite" ? progress.grew_min : 0;
  return { text, note: grew ? `${length(grew)} more to do than four weeks ago.` : null };
}

export { plural };

/** "2nd", "3rd", "21st". */
export function ordinal(n: number): string {
  const teen = n % 100 > 10 && n % 100 < 14;
  const end = teen ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${String(n)}${end}`;
}
