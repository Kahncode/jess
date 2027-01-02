// What the Week reads: the events and blocks of a period from Jess's copy of your calendars, and each calendar's health.

import { api, dataOf, type Schemas } from "@/api/client";
import { addUnits } from "@/routes/projects/repeats";
import { liveQuery } from "@/shell/live";

export type Period = Schemas["PeriodShown"];
/** With what to know before it, when it is a meeting read for the Week. */
export type CalendarEvent = Schemas["CalendarEventView"] & Partial<Schemas["EventWithNotes"]>;
export type Block = Schemas["BlockView"];
export type Calendar = Schemas["CalendarHealth"];
export type Trip = Schemas["TripView"];
export type PlanDay = Schemas["PlanDay"];

export const addDays = (day: string, count: number) => addUnits(day, count, "days");

/** The seven days of the week `day` is in. `firstDay`: 1 is Monday, 7 Sunday, as the locale has it. */
export function weekOf(day: string, firstDay: number): string[] {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
  const first = addDays(day, -((weekday - firstDay + 7) % 7));
  return Array.from({ length: 7 }, (_, n) => addDays(first, n));
}

const around = (first: string) => ({
  starts_at: `${addDays(first, -1)}T00:00:00Z`,
  ends_at: `${addDays(first, 8)}T00:00:00Z`,
});

/** A week from its first day. A day more on each side, so it is whole in every time zone. */
export const weekQuery = (first: string) =>
  liveQuery({
    queryKey: ["week", first],
    queryFn: async () => {
      const query = around(first);
      return dataOf(await api.GET("/api/calendar/events", { params: { query } }));
    },
    tables: ["calendar_events", "calendars", "connections", "blocks", "items", "settings"],
  });

/** The week's trips, with their times or why they have none. */
export const tripsQuery = (first: string) =>
  liveQuery({
    queryKey: ["week-trips", first],
    queryFn: async () => dataOf(await api.GET("/api/travel", { params: { query: around(first) } })),
    tables: ["travel_blocks", "calendar_events", "blocks"],
  });

/** Of each day: your windows, and the time left. */
export const daysQuery = (first: string) =>
  liveQuery({
    queryKey: ["week-days", first],
    queryFn: async () => {
      const query = { first, last: addDays(first, 6) };
      return dataOf(await api.GET("/api/plan/days", { params: { query } }));
    },
    tables: [
      "windows",
      "time_ranges",
      "rules",
      "calendar_events",
      "calendars",
      "connections",
      "blocks",
      "travel_blocks",
      "items",
      "settings",
      "trips",
      "time_off",
      "holiday_calendars",
      "holidays_left_out",
      "holidays_worked",
    ],
  });

/** Why a block is where it is, and where else it fits. */
export const placeQuery = (block: string) =>
  liveQuery({
    queryKey: ["block-place", block],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/blocks/{block_id}/place", { params: { path: { block_id: block } } }),
      ),
    tables: [
      "blocks",
      "calendar_events",
      "calendars",
      "connections",
      "travel_blocks",
      "windows",
      "time_ranges",
      "rules",
      "items",
      "item_links",
      "settings",
      "plan_runs",
    ],
  });

/** How long a trip takes each way. Google's times are never kept, so they are asked when the trip opens. */
export const waysQuery = (trip: string) =>
  liveQuery({
    queryKey: ["trip-ways", trip],
    queryFn: async () =>
      dataOf(await api.GET("/api/travel/{trip_id}/ways", { params: { path: { trip_id: trip } } })),
    tables: ["travel_blocks", "travel_rules"],
  });
