// The clock you live by: home's, and each trip's while it lasts (tech §3.10). The Week and a trip's page are drawn by it;
// Today is by the device's.

import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";

import { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import { awayQuery, type TripFacts, type Trips } from "./data";

/** What you leave with is still by the clock you leave: a flight at 09:00 from home begins at 09:00. */
const SETTING_OFF_MS = 1;

/** By home's clock, then by each trip's. The device's until the trips are read, or when nobody said where home is. */
export function yourFormat(format: Formatter, trips: Trips | undefined): Formatter {
  if (!trips?.home_zone) return format;
  const starts = new Set(trips.trips.map((trip) => Date.parse(trip.starts_at)));
  const turns = trips.zones.map(({ starts_at, time_zone: zone }) => {
    const at = Date.parse(starts_at);
    return { at: at + (starts.has(at) ? SETTING_OFF_MS : 0), zone };
  });
  return new Formatter(format.locale, trips.home_zone, turns);
}

/** As if you said yes to it, whatever your other trips. */
export function tripFormat(format: Formatter, trip: TripFacts): Formatter {
  const { home_zone: home, time_zone: zone, starts_at, ends_at } = trip;
  if (home === null) return format;
  return new Formatter(format.locale, home, [
    { at: Date.parse(starts_at) + SETTING_OFF_MS, zone },
    ...(ends_at ? [{ at: Date.parse(ends_at), zone: home }] : []),
  ]);
}

/** Home's clock alone. */
export function useHomeFormat(): Formatter {
  const format = useFormat();
  const { data: trips } = useQuery(awayQuery);
  const home = trips?.home_zone ?? format.timeZone;
  return useMemo(() => new Formatter(format.locale, home), [format.locale, home]);
}
