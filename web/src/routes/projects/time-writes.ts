// How an item repeats and reminds: setting a repeat, moving or skipping one of its times, adding and removing a
// reminder. Each write's line says what it did in the voice's words (voice-patterns.md, Repeats and reminders), with
// Undo; the page, the lists and Automations follow the live stream, and this tab refetches at once.

import { queryOptions, skipToken, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { liveQuery } from "@/shell/live";
import { type Call, useWrite, type Written } from "@/shell/undo-context";
import { clock, type Occurrence, onDay, repeatLine, whenOf } from "./repeats";

export type Repeat = Schemas["OnSchedule"] | Schemas["AfterDone"];
export type ReminderWhen = Schemas["At"] | Schemas["BeforeDue"] | Schemas["OnCondition"];
export type Reminder = Schemas["ReminderView"];

/** An item's reminders, the oldest first. What they say back names other items, so any change refetches them. */
export const remindersQuery = (id: string) =>
  liveQuery({
    queryKey: ["reminders", id],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/items/{item_id}/reminders", { params: { path: { item_id: id } } }),
      ),
    tables: ["change_sets"],
  });

/** The next times it would come, on this schedule, as the server would create them; none asked for without one. */
export const repeatTimesQuery = (id: string, schedule: Schemas["OnSchedule"] | null) =>
  queryOptions({
    queryKey: ["repeat-times", id, schedule],
    queryFn: schedule
      ? async () =>
          dataOf(
            await api.GET("/api/items/{item_id}/repeat/times", {
              params: { path: { item_id: id }, query: schedule },
            }),
          )
      : skipToken,
    // Its times may be ticked, moved or skipped meanwhile
    meta: { tables: ["occurrences"] },
  });

type Write = <T extends Written>(call: Call<T>, said?: (written: T) => string) => Promise<T>;

const item = (id: string) => ({ params: { path: { item_id: id } } });
const occurrence = (id: string) => ({ params: { path: { occurrence_id: id } } });

/** Setting how it repeats, and moving or skipping one of its times. */
function repeatWrites(write: Write, format: Formatter) {
  return {
    repeat: (id: string, repeat: Repeat) =>
      write(
        (init) =>
          api.PUT("/api/items/{item_id}/repeat", { ...item(id), body: { repeat }, ...init }),
        (done) => repeatLine(format, done.value),
      ),
    /** "This one moved to Sat 19/12 10:00. The others stay" */
    move: (id: string, dueOn: string, dueTime: string | null) =>
      write(
        (init) =>
          api.POST("/api/occurrences/{occurrence_id}/move", {
            ...occurrence(id),
            body: { due_on: dueOn, due_time: dueTime },
            ...init,
          }),
        () => {
          const at = dueTime ? ` ${clock(format, dueTime)}` : "";
          return `This one moved to ${onDay(format, dueOn)}${at}. The others stay`;
        },
      ),
    /** "Skipped Sun 20/12, 08:00. Next: Sun 20/12, 20:00" */
    skip: (skipped: Occurrence, next: Occurrence | null) =>
      write(
        (init) =>
          api.POST("/api/occurrences/{occurrence_id}/skip", { ...occurrence(skipped.id), ...init }),
        () => {
          const then = next ? `. Next: ${whenOf(format, next)}` : "";
          return `Skipped ${whenOf(format, skipped)}${then}`;
        },
      ),
  };
}

/** Adding a reminder, whose line is what Jess says back ("I'll remind you Thu 17/12 at 14:30."), and removing one. */
function reminderWrites(write: Write) {
  return {
    remind: (id: string, when: ReminderWhen) =>
      write((init) =>
        api.POST("/api/items/{item_id}/reminders", { ...item(id), body: { when }, ...init }),
      ),
    unremind: (id: string) =>
      write((init) =>
        api.DELETE("/api/reminders/{reminder_id}", {
          params: { path: { reminder_id: id } },
          ...init,
        }),
      ),
  };
}

export function useTimeWrites() {
  const write = useWrite();
  const format = useFormat();
  const queryClient = useQueryClient();
  return useMemo(() => {
    // Refetched at once in this tab, as the live stream does in the others
    const fresh: Write = async (call, said) => {
      const done = await write(call, said);
      for (const key of ["items", "item", "reminders"])
        void queryClient.invalidateQueries({ queryKey: [key] });
      return done;
    };
    return { ...repeatWrites(fresh, format), ...reminderWrites(fresh) };
  }, [write, format, queryClient]);
}

export type TimeWrites = ReturnType<typeof useTimeWrites>;
