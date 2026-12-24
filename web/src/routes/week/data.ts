// What the Week reads: the events and blocks of a period from Jess's copy of your calendars, and each calendar's health.

import { api, dataOf, type Schemas } from "@/api/client";
import { addUnits } from "@/routes/projects/repeats";
import { liveQuery } from "@/shell/live";

export type Period = Schemas["CalendarPeriod"];
export type CalendarEvent = Schemas["CalendarEventView"];
export type Block = Schemas["BlockView"];
export type Calendar = Schemas["CalendarHealth"];

export const addDays = (day: string, count: number) => addUnits(day, count, "days");

/** The seven days of the week `day` is in. `firstDay`: 1 is Monday, 7 Sunday, as the locale has it. */
export function weekOf(day: string, firstDay: number): string[] {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
  const first = addDays(day, -((weekday - firstDay + 7) % 7));
  return Array.from({ length: 7 }, (_, n) => addDays(first, n));
}

/** A week from its first day. A day more on each side, so it is whole in every time zone. */
export const weekQuery = (first: string) =>
  liveQuery({
    queryKey: ["week", first],
    queryFn: async () => {
      const query = {
        starts_at: `${addDays(first, -1)}T00:00:00Z`,
        ends_at: `${addDays(first, 8)}T00:00:00Z`,
      };
      return dataOf(await api.GET("/api/calendar/events", { params: { query } }));
    },
    tables: ["calendar_events", "calendars", "connections", "blocks", "items", "settings"],
  });
