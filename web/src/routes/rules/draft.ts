// A rule while it is typed: every field a kind may have, and the parameters they make once they are whole.

import { type Times, typedRange } from "@/routes/windows/typed";
import { hoursOf } from "@/routes/windows/week";
import type { Kind, Parameters } from "./data";

export interface Draft {
  windows: readonly string[];
  days: readonly number[];
  times: Times;
  hours: string;
  minutes: string;
  breaks: string;
  tasks: string;
  /** The only week a day's limit holds for, by its first day; null for every week. */
  week: string | null;
  /** What a day's limit counts. */
  counts: "time" | "tasks";
  /** Its part of the day, or the whole of it. */
  part: "whole" | "part";
}

const EMPTY: Draft = {
  windows: [],
  days: [],
  times: { from: "12:00", to: "14:00" },
  hours: "",
  minutes: "",
  breaks: "",
  tasks: "",
  week: null,
  counts: "time",
  part: "whole",
};

/** What a rule says now, to change it; nothing yet for a new one. */
export function draftOf(parameters?: Parameters): Draft {
  if (!parameters) return EMPTY;
  const all = parameters as Partial<Record<string, unknown>>;
  const number = (name: string) => (typeof all[name] === "number" ? all[name] : null);
  const minutes = number("minutes");
  const hours = minutes === null ? 0 : Math.floor(minutes / 60);
  const rest = minutes === null ? 0 : minutes % 60;
  const time = (name: string) => (typeof all[name] === "string" ? all[name].slice(0, 5) : null);
  const [from, to] = [time("starts"), time("ends")];
  return {
    windows: parameters.kind === "hours" ? parameters.windows : [],
    days: "days" in parameters ? (parameters.days ?? []) : [],
    times: from && to ? { from, to } : EMPTY.times,
    hours: hours ? String(hours) : "",
    minutes: rest ? String(rest) : "",
    breaks: String(number("break_minutes") ?? ""),
    tasks: String(number("tasks") ?? ""),
    week: parameters.kind === "limit_day" ? (parameters.week ?? null) : null,
    counts: number("tasks") === null ? "time" : "tasks",
    part: from ? "part" : "whole",
  };
}

const DAY = 24 * 60;
export const WEEK = 7 * DAY;
const MOST_TASKS = 100;

function whole(value: number, most: number): number | null {
  return Number.isInteger(value) && value >= 1 && value <= most ? value : null;
}

/** The length typed in hours and minutes; null when there is none, or it is out of bounds. */
export const lengthOf = (draft: Pick<Draft, "hours" | "minutes">, most: number) =>
  whole(Number(draft.hours) * 60 + Number(draft.minutes), most);

function dayLimit(draft: Draft): Parameters | null {
  const minutes = draft.counts === "time" ? lengthOf(draft, DAY) : null;
  const tasks = draft.counts === "tasks" ? whole(Number(draft.tasks), MOST_TASKS) : null;
  const range = draft.part === "part" ? typedRange(draft.times) : null;
  if ((minutes ?? tasks) === null || (draft.part === "part" && !range)) return null;
  const days = draft.days.length ? [...draft.days] : null;
  return {
    kind: "limit_day",
    minutes,
    tasks,
    days,
    week: draft.week,
    ...(range && hoursOf(range)),
  };
}

/** The parameters it makes; null while something is missing or out of bounds. */
export function parametersOf(kind: Kind, draft: Draft): Parameters | null {
  const days = draft.days.length ? [...draft.days] : null;
  const minutes = lengthOf(draft, kind === "limit_week" ? WEEK : DAY);
  switch (kind) {
    case "hours":
      return draft.windows.length || days ? { kind, windows: [...draft.windows], days } : null;
    case "no_go":
    case "preferred": {
      const range = typedRange(draft.times);
      return range && { kind, days, ...hoursOf(range) };
    }
    case "limit_day":
      return dayLimit(draft);
    case "gap":
    case "limit_week":
    case "longest_task":
      return minutes ? { kind, minutes } : null;
    case "longest_without_break": {
      const breaks = whole(Number(draft.breaks), DAY);
      return minutes && breaks ? { kind, minutes, break_minutes: breaks } : null;
    }
    case "break_per_hour": {
      const breaks = whole(Number(draft.breaks), 60);
      return breaks ? { kind, break_minutes: breaks } : null;
    }
  }
}
