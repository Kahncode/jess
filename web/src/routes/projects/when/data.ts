// When a task or project can happen (features §7): what Jess answers for the next four weeks, and what it would answer
// for the hours in the form, before they are saved.

import { useQuery } from "@tanstack/react-query";

import { api, dataOf, type Schemas, send } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type CanHappen = Schemas["CanHappen"];
export type ItemHours = Schemas["ItemHours"];

const DAYS = 28;
const TABLES = [
  "windows",
  "time_ranges",
  "opening_hours",
  "rules",
  "rule_windows",
  "items",
  "item_people",
  "people",
  "spaces",
  "settings",
];

/** From the start of `today`, YYYY-MM-DD, so that it is asked once a day. */
function period(today: string) {
  const starts = new Date(`${today}T00:00:00`);
  const ends = new Date(starts);
  ends.setDate(ends.getDate() + DAYS);
  return { starts_at: starts.toISOString(), ends_at: ends.toISOString() };
}

const path = (id: string) => ({ item_id: id });

export const canHappenQuery = (id: string, today: string) =>
  liveQuery({
    queryKey: ["can-happen", id, today],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/items/{item_id}/can-happen", {
          params: { path: path(id), query: period(today) },
        }),
      ),
    tables: TABLES,
  });

/** What it would be with these hours, as JSON; null while they aren't whole. The last answer stays meanwhile. */
export function useTried(id: string, today: string, hours: string | null) {
  return useQuery({
    queryKey: ["can-happen", id, today, hours],
    queryFn: () =>
      send((init) =>
        api.POST("/api/items/{item_id}/can-happen", {
          params: { path: path(id) },
          body: { hours: JSON.parse(hours ?? "") as ItemHours, ...period(today) },
          ...init,
        }),
      ),
    meta: { tables: TABLES },
    enabled: hours !== null,
    placeholderData: (before: CanHappen | undefined) => before,
    gcTime: 0,
  });
}
