// A trip in words (plan-time-off.js, "Lisbon trip"): its name, its days by home's clock, and how far its time is from home's.

import type { Formatter } from "@/lib/format";
import { cityOf, minutesAhead, sameClock } from "@/lib/time-zones";
import { length } from "@/routes/projects/words";
import type { Away, TripFacts } from "./data";

export const tripName = ({ place }: Pick<TripFacts, "place">) => `${place} trip`;

/** Whether its time is home's: nothing that follows you moves. */
export const atHomesTime = ({ time_zone: zone, home_zone: home, starts_at: at }: TripFacts) =>
  home === null || sameClock(zone, home, new Date(at));

/** Across the week: "Lisbon trip, in Lisbon time". */
export function bandName(trip: Away): string {
  if (atHomesTime(trip)) return tripName(trip);
  return `${tripName(trip)}, in ${trip.home_time ? "home" : cityOf(trip.time_zone)} time`;
}

/** "It is 1 h behind home.", when its clock isn't home's. */
export function aheadOfHome(trip: TripFacts): string | undefined {
  if (trip.home_zone === null || atHomesTime(trip)) return undefined;
  const minutes = minutesAhead(trip.time_zone, trip.home_zone, new Date(trip.starts_at));
  if (!minutes) return "It is at the same time as home then.";
  return `It is ${length(Math.abs(minutes))} ${minutes > 0 ? "ahead of" : "behind"} home.`;
}

/** Its first and last day by home's clock, as you change them; no last one until you are back. */
export function daysAway(
  format: Formatter,
  trip: TripFacts,
): { first: string; last: string | null } {
  // One that ends at midnight isn't on the next day
  const last = trip.ends_at && format.dayKey(new Date(Date.parse(trip.ends_at) - 1));
  return { first: format.dayKey(trip.starts_at), last };
}

const NOON = 12 * 60;

/** "Mon 21/12 to Wed 23/12". */
export function tripDays(format: Formatter, trip: TripFacts): string {
  const { first, last } = daysAway(format, trip);
  const day = (key: string) => format.shortDay(format.moment(key, NOON));
  return last ? `${day(first)} to ${day(last)}` : `From ${day(first)}, until you're back`;
}
