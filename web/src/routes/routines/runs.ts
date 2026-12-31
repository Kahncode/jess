// What a routine Jess ships showed last (features §10), such as this morning's brief: from Jess, with the last one kept on
// the device and read there when Jess can't be reached (tech §1.16).

import { api, dataOf, type Schemas } from "@/api/client";
import { loadShown, saveShown } from "@/lib/offline";
import { liveQuery } from "@/shell/live";

export type RoutineRun = Schemas["RoutineRunView"];
export type ShownPart = Schemas["ShownPart"];
export type PartRow = Schemas["PartRow"];
/** Those shown on Today. */
export type OnToday = "brief" | "wrap";

export interface RunRead {
  /** Null: it never ran, or you deleted it. */
  run: RoutineRun | null;
  saved: boolean;
}

// While the copy shown is the device's, how often Jess is tried again
const RETRY_MS = 30_000;

async function readLast(shipped: OnToday): Promise<RoutineRun | null> {
  const routines = dataOf(await api.GET("/api/routines"));
  const id = routines.find((routine) => routine.shipped === shipped)?.id;
  if (!id) return null;
  const params = { path: { routine_id: id }, query: { limit: 1 } };
  const [last] = dataOf(await api.GET("/api/routines/{routine_id}/runs", { params }));
  return last ?? null;
}

export const lastRunQuery = (shipped: OnToday) => ({
  ...liveQuery({
    queryKey: ["routine-run", shipped],
    queryFn: async (): Promise<RunRead> => {
      let run: RoutineRun | null;
      try {
        run = await readLast(shipped);
      } catch (error) {
        // A refusal is shown as it is; only a server out of reach falls back to what the device kept
        if (!(error instanceof TypeError)) throw error;
        const saved = await loadShown(shipped).catch(() => undefined);
        if (saved === undefined) throw error;
        return { run: saved, saved: true };
      }
      await saveShown(shipped, run).catch(() => undefined);
      return { run, saved: false };
    },
    // A part of your own ends after the others: its run says so
    tables: ["change_sets", "runs", "decisions"],
  }),
  // Also offline: it then reads what the device kept
  networkMode: "always" as const,
  refetchInterval: (query: { state: { data: RunRead | undefined } }) =>
    query.state.data?.saved ? RETRY_MS : (false as const),
});
