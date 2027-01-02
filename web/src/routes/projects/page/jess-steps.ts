// What Jess does next on a task, project or goal: its reminders, when it chases who you wait on, and the next time of a
// repeating task of its own. Each says how to skip it, where that can be.

import { useQuery } from "@tanstack/react-query";

import type { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { addUnits, onDay, whenOf } from "../repeats";
import { type Reminder, remindersQuery, type TimeWrites, useTimeWrites } from "../time-writes";
import { dueDay } from "../words";
import { type ItemWrites, useItemWrites } from "../writes";

export interface Step {
  key: string;
  when: string;
  what: string;
  /** None: it comes with something else, such as the due date. */
  skip: (() => Promise<unknown>) | null;
}

/** "Remind you", or for one that says more than its time, "Remind you when Book the room is done, …". */
function whatOf(reminder: Reminder): string {
  if (reminder.kind === "at") return "Remind you";
  return reminder.said.replace(/^I'll remind you/, "Remind you").replace(/\.$/, "");
}

const reminderSteps = (format: Formatter, writes: TimeWrites, reminders: readonly Reminder[]) =>
  reminders.flatMap((reminder): Step[] => {
    if (!reminder.next_at) return [];
    const skip = reminder.kind === "before_due" ? null : () => writes.unremind(reminder.id);
    return [
      { key: reminder.id, when: format.when(reminder.next_at), what: whatOf(reminder), skip },
    ];
  });

/** Chasing, or looking again at what a task of its own waits for. Skipped, it comes a week later. */
function chaseStep(format: Formatter, writes: ItemWrites, item: Detail): Step[] {
  const { wait } = item;
  if (item.status !== "waiting" || !wait) return [];
  const own = item.owner === "jess";
  const today = format.dayKey(new Date());
  const later = addUnits(wait.chase_on > today ? wait.chase_on : today, 1, "weeks");
  const said = `I ${own ? "look again" : "chase"} ${onDay(format, later)}`;
  return [
    {
      key: "chase",
      when: dueDay(format, wait.chase_on),
      what: own ? "Look at it again" : `Chase ${wait.who}`,
      skip: () =>
        writes.wait(item.id, { who: wait.who, what: wait.what, chase_on: later }, () => said),
    },
  ];
}

/** A repeating task of its own, before its time comes. */
function nextTimeStep(format: Formatter, writes: TimeWrites, item: Detail): Step[] {
  const next = item.occurrence;
  if (item.owner !== "jess" || !next || new Date(next.due_at) <= new Date()) return [];
  const skip = item.repeat.series?.kind === "schedule" ? () => writes.skip(next, null) : null;
  return [{ key: next.id, when: whenOf(format, next), what: "Start on it", skip }];
}

export function useJessSteps(item: Detail): Step[] {
  const format = useFormat();
  const times = useTimeWrites();
  const items = useItemWrites();
  const { data: reminders = [] } = useQuery(remindersQuery(item.id));
  return [
    ...nextTimeStep(format, times, item),
    ...chaseStep(format, items, item),
    ...reminderSteps(format, times, reminders),
  ];
}
