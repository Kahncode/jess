// Your routines (features §10, docs/as-built/routines.md): each made of parts, in their order, each on or off.
// Shown on a routine's page in Automations and on the onboarding's card.

import { api, dataOf, type Schemas } from "@/api/client";
import { addUnits } from "@/routes/projects/repeats";
import { liveQuery } from "@/shell/live";

export type MadeRoutine = Schemas["RoutineListed"];
export type RoutineSpec = Schemas["RoutineSpec"];
export type PartView = Schemas["RoutinePartView"];
export type PartSpec = Schemas["RoutinePartSpec"];
export type Part = PartSpec["part"];
export type OwnPart = Schemas["OwnPart"];
export type Schedule = Schemas["Schedule"];
export type Tried = Schemas["TriedPart"];

// Your windows, your time zone and the brain's pages are in it too, each changed by a change set; a run moves its time on
export const routinesQuery = liveQuery({
  queryKey: ["routines"],
  queryFn: async () => dataOf(await api.GET("/api/routines")),
  tables: ["change_sets", "runs"],
});

// Fixed in each release
export const builtInQuery = liveQuery({
  queryKey: ["routines", "parts"],
  queryFn: async () => dataOf(await api.GET("/api/routines/parts")),
  tables: [],
});

/** What a try of a part gives, once its run ended. */
export const triedQuery = (runId: string) =>
  liveQuery({
    queryKey: ["routines", "tries", runId],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/routines/parts/tries/{run_id}", {
          params: { path: { run_id: runId } },
        }),
      ),
    tables: ["runs"],
  });

export const slowBurnQuery = liveQuery({
  queryKey: ["slow-burn", "spaces"],
  queryFn: async () => dataOf(await api.GET("/api/slow-burn/spaces")),
  tables: ["spaces"],
});

/** How far ahead an event can be picked. */
const AHEAD_DAYS = 90;

/** What is in your calendars from this day on. */
export const comingQuery = (day: string) =>
  liveQuery({
    queryKey: ["routines", "coming", day],
    queryFn: async () => {
      const starts_at = `${day}T00:00:00Z`;
      const ends_at = `${addUnits(day, AHEAD_DAYS, "days")}T00:00:00Z`;
      const query = { starts_at, ends_at };
      return dataOf(await api.GET("/api/calendar/events", { params: { query } }));
    },
    tables: ["calendar_events", "calendars"],
  });

/** Every part is off, or there is none: it doesn't run. */
export const isEmpty = (routine: MadeRoutine) => !routine.parts.some((part) => part.is_on);

/** One Jess ships, whatever you changed in it. */
export const isShipped = (routine: MadeRoutine) => routine.shipped !== null;

export const isReview = (routine: MadeRoutine) => routine.shipped === "weekly_review";

/** The routine as the API takes it. */
export const specOf = ({ name, schedule, answered, parts }: MadeRoutine): RoutineSpec => ({
  name,
  schedule,
  answered,
  parts: parts.map(({ id, is_on, part }) => ({ id, is_on, part })),
});

/** The list with the one at `from` a place up (-1) or down (1). */
export function moved<T>(list: readonly T[], from: number, by: -1 | 1): T[] {
  const next = [...list];
  const [one] = next.splice(from, 1);
  if (one !== undefined) next.splice(from + by, 0, one);
  return next;
}
