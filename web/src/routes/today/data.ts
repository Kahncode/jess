// What Today reads: the day where you are, from Jess, with the last one kept on the device and shown read only when Jess
// can't be reached (tech §1.16); and a replan under way.

import { api, dataOf, type Schemas } from "@/api/client";
import { loadDay, saveDay } from "@/lib/offline";
import { liveQuery } from "@/shell/live";

export type DayView = Schemas["DayView"];
export type DayTask = Schemas["DayTask"];
export type Trip = Schemas["TripView"];

export interface DayRead {
  view: DayView;
  /** When Jess gave it, as ISO. */
  at: string;
  /** Read from the device: Jess couldn't be reached. It may be of an earlier day. */
  saved: boolean;
}

const TABLES = [
  "blocks",
  "calendar_events",
  "calendars",
  "change_sets",
  "connections",
  "items",
  "occurrences",
  "settings",
  "travel_blocks",
  "windows",
];
// While the copy shown is the device's, how often Jess is tried again
const RETRY_MS = 30_000;

export const dayKey = (day: string, zone: string) => ["day", day, zone] as const;

async function readDay(day: string, zone: string): Promise<DayRead> {
  const params = { path: { day }, query: { zone } };
  const view = dataOf(await api.GET("/api/days/{day}", { params }));
  return { view, at: new Date().toISOString(), saved: false };
}

/** Today, kept on the device each time it is read. */
export const todayQuery = (day: string, zone: string) => ({
  ...liveQuery({
    queryKey: dayKey(day, zone),
    queryFn: async (): Promise<DayRead> => {
      let read: DayRead;
      try {
        read = await readDay(day, zone);
      } catch (error) {
        // A refusal is shown as it is; only a server out of reach falls back to what the device kept
        if (!(error instanceof TypeError)) throw error;
        const saved = await loadDay().catch(() => undefined);
        if (!saved) throw error;
        return { ...saved, saved: true };
      }
      await saveDay({ view: read.view, at: read.at }).catch(() => undefined);
      return read;
    },
    tables: TABLES,
  }),
  // Also offline: it then reads what the device kept
  networkMode: "always" as const,
  refetchInterval: (query: { state: { data: DayRead | undefined } }) =>
    query.state.data?.saved ? RETRY_MS : (false as const),
});

/** Another day, such as tomorrow: not kept. */
export const otherDayQuery = (day: string, zone: string) =>
  liveQuery({
    queryKey: dayKey(day, zone),
    queryFn: () => readDay(day, zone),
    tables: TABLES,
  });

export const planQuery = liveQuery({
  queryKey: ["plan"],
  queryFn: async () => dataOf(await api.GET("/api/plan")),
  tables: ["plan_runs"],
});
