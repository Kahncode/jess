// The people around you, as the API gives them (docs/as-built/people.md): where and when each can be reached.

import { useQuery } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { deviceTimeZone } from "@/lib/format";
import { liveQuery } from "@/shell/live";
import { settingsQuery } from "@/shell/queries";

export type Person = Schemas["PersonView"];
export type Address = Schemas["AddressView"];

/** Everyone, by name. Two people may have the same one. */
export const peopleQuery = liveQuery({
  queryKey: ["people"],
  queryFn: async () => dataOf(await api.GET("/api/people")),
  tables: [
    "people",
    "organisations",
    "contact_addresses",
    "opening_hours",
    "time_ranges",
    "brain_pages",
  ],
});

/** Your time zone, once your settings are read. */
export function useYourZone(): string | undefined {
  const { data: settings } = useQuery(settingsQuery);
  return settings && (settings.home_time_zone ?? settings.time_zone ?? deviceTimeZone());
}
