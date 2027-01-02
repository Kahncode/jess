// Your trips (features §7b): each with what its page shows, the time zone you are in from one to the next, and the writes.

import { useQueryClient } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery, readAgain } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Trips = Schemas["TripsShown"];
/** A trip of yours. Named apart from the trips to and from an appointment (`TripView`). */
export type Away = Schemas["TripShown"];
export type TripPage = Schemas["TripPage"];
/** What is said of a trip, yours or only found. */
export type TripFacts = Omit<Schemas["TripBeside"], "kind">;
export type Changes = Schemas["TripToChange"];

const TABLES = ["trips", "trip_events", "items", "settings"];

export const awayQuery = liveQuery({
  queryKey: ["trips"],
  queryFn: async () => dataOf(await api.GET("/api/trips")),
  tables: TABLES,
});

const at = (trip: string) => ({ params: { path: { trip_id: trip } } });

export const tripQuery = (trip: string) =>
  liveQuery({
    queryKey: ["trip", trip],
    queryFn: async () => dataOf(await api.GET("/api/trips/{trip_id}", at(trip))),
    tables: [...TABLES, "trip_items", "spaces"],
  });

export function useTripWrites(trip: string) {
  const write = useWrite();
  const client = useQueryClient();
  return {
    change: (body: Changes) =>
      write((init) => api.PATCH("/api/trips/{trip_id}", { ...at(trip), body, ...init })),
    remove: () => write((init) => api.DELETE("/api/trips/{trip_id}", { ...at(trip), ...init })),
    setWait: async (item: string, waits: boolean) => {
      const path = { trip_id: trip, item_id: item };
      await write((init) =>
        api.PUT("/api/trips/{trip_id}/waits/{item_id}", {
          params: { path },
          body: { waits },
          ...init,
        }),
      );
      await readAgain(client, tripQuery(trip).queryKey);
    },
  };
}
