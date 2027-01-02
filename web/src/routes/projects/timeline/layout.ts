// Where each item is on the timeline: its project, its place in days since the first one shown, or the lane of what has
// no time yet. By the clock, so a day the clocks change on is as wide as the others.

import type { BarKind, TimelineGroup, TimelineProps, TimelineRow } from "@/components/timeline";
import type { Formatter } from "@/lib/format";
import { addDays, weekOf } from "@/routes/week/data";
import type { TimedItem, TimelineData } from "./data";
import type { Scale } from "./search";
import { daysBetween, dueWords, roomOf, saidOf } from "./words";

const DAYS: Record<Scale, number> = { "2w": 14, "5w": 35, "3m": 91 };

export interface Group {
  /** Null: those in no project. */
  project: TimedItem | null;
  rows: TimedItem[];
}

export interface Grouped {
  groups: Group[];
  /** No time yet: the projects with nothing in them too, those within them included, so nothing is lost. */
  unplanned: TimedItem[];
  projects: ReadonlyMap<string, TimedItem>;
  /** Every one of them, in the order shown: for moving with the keys. */
  order: TimedItem[];
}

const firstDay = (format: Formatter, now: Date) => {
  const today = format.dayKey(now);
  return weekOf(today, format.firstDayOfWeek())[0] ?? today;
};

/** The projects the items are in, and those these are in. */
function filledBy(items: TimedItem[], projects: Grouped["projects"]): Set<string> {
  const filled = new Set<string>();
  for (const item of items) {
    let id = item.project_id;
    while (id && !filled.has(id)) {
      filled.add(id);
      id = projects.get(id)?.project_id ?? null;
    }
  }
  return filled;
}

export function grouped(data: TimelineData, format: Formatter, now: Date): Grouped {
  const first = firstDay(format, now);
  // What was done before this week is no longer news
  const shown = data.items.filter(
    (item) => item.status !== "done" || (item.ends_at && format.dayKey(item.ends_at) >= first),
  );
  const timed = shown.filter((item) => item.starts_at);
  const groups = [...data.projects, null]
    .map((project) => ({
      project,
      rows: timed.filter((item) => item.project_id === (project?.id ?? null)),
    }))
    .filter(({ project, rows }) => rows.length > 0 || (project?.due ?? project?.starts_at));
  const projects = new Map(data.projects.map((project) => [project.id, project]));
  const filled = filledBy(shown, projects);
  const empty = data.projects.filter(
    (project) => !project.due && !project.starts_at && !filled.has(project.id),
  );
  const unplanned = [...shown.filter((item) => !item.starts_at), ...empty];
  const order = groups.flatMap(({ project, rows }) => (project ? [project, ...rows] : rows));
  return {
    groups,
    unplanned,
    projects,
    order: [...order, ...unplanned],
  };
}

export function kindOf(item: TimedItem): BarKind {
  if (item.status === "done") return "done";
  if (item.waiting_on) return "waiting";
  return item.status === "in_progress" ? "active" : "planned";
}

/** 04/01, also in the next year: the weeks follow each other. */
const weekLabel = (format: Formatter, day: string) => {
  const noon = new Date(`${day}T12:00:00`);
  return format.monthDay(noon, noon);
};

/** The marks across the top: each day, each week, or each month. */
function ticksOf(format: Formatter, first: string, scale: Scale): TimelineProps["ticks"] {
  const days = Array.from({ length: DAYS[scale] }, (_, at) => ({ at, day: addDays(first, at) }));
  if (scale === "2w")
    return days.map(({ at, day }) => {
      const { letter, number } = format.columnDay(day);
      return { at, label: `${letter} ${number}` };
    });
  if (scale === "5w")
    return days
      .filter(({ at }) => at % 7 === 0)
      .map(({ at, day }) => ({ at, label: weekLabel(format, day) }));
  const months = days.filter(({ day }) => day.endsWith("-01"));
  const named = months.map(({ at, day }) => ({ at, label: format.month(day) }));
  // The month it begins in, when there is room for its name
  return (named[0]?.at ?? 0) > 10 ? [{ at: 0, label: format.month(first) }, ...named] : named;
}

/** The chart as it is drawn: the rows of each project, with their places in days. */
export function chartOf(
  format: Formatter,
  { groups }: Pick<Grouped, "groups">,
  scale: Scale,
  now: Date,
): Pick<TimelineProps, "days" | "today" | "ticks" | "groups"> {
  const first = firstDay(format, now);
  const at = (moment: string | Date) =>
    daysBetween(first, format.dayKey(moment)) + format.clock(moment) / 24;
  const due = (item: TimedItem) => (item.due ? daysBetween(first, item.due) : undefined);
  const row = (item: TimedItem): TimelineRow => ({
    id: item.id,
    title: item.title,
    said: saidOf(format, item, now),
    kind: kindOf(item),
    from: at(item.starts_at ?? now),
    to: at(item.ends_at ?? now),
    day: item.on_date !== null,
    late: item.latest ? at(item.latest.ends_at) : undefined,
    tight: roomOf(format, item, now)?.tight,
    due: item.status === "done" ? undefined : due(item),
    when: format.day(item.starts_at ?? now, now),
    after: item.after.map((each) => each.id),
  });
  return {
    days: DAYS[scale],
    today: at(now),
    ticks: ticksOf(format, first, scale),
    groups: groups.map(({ project, rows }): TimelineGroup => ({
      id: project?.id ?? "alone",
      title: project?.title ?? "On its own",
      said: (project && dueWords(format, project, now)) ?? undefined,
      due: project ? due(project) : undefined,
      opens: project !== null,
      rows: rows.map(row),
    })),
  };
}
