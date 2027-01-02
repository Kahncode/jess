// A trip as the API gives it: Lisbon, from Monday 21/12/26 at 09:00 to Wednesday 23/12 at 18:45, for someone who lives
// in Paris.

import type { Schemas } from "@/api/client";

export const LISBON: Schemas["TripShown"] = {
  id: "lisbon",
  place: "Lisbon",
  time_zone: "Europe/Lisbon",
  home_zone: "Europe/Paris",
  home_time: false,
  starts_at: "2026-12-21T08:00:00Z",
  ends_at: "2026-12-23T17:45:00Z",
  base_address: null,
  bike: false,
  project: "Lisbon",
  project_id: "p-lisbon",
  events: [],
  travel_days: ["2026-12-21", "2026-12-23"],
};

/** What is said of it before your yes. */
export function facts(): Omit<Schemas["TripBeside"], "kind"> {
  const { place, time_zone, home_zone, starts_at, ends_at } = LISBON;
  const { base_address, bike, project, events, travel_days } = LISBON;
  const where = { place, time_zone, home_zone, base_address, bike, project };
  return { ...where, starts_at, ends_at, events, travel_days };
}

export const TRIPS: Schemas["TripsShown"] = {
  home_zone: "Europe/Paris",
  zones: [
    { starts_at: LISBON.starts_at, time_zone: "Europe/Lisbon" },
    { starts_at: "2026-12-23T17:45:00Z", time_zone: "Europe/Paris" },
  ],
  trips: [LISBON],
};
