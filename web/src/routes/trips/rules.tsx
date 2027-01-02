// What a trip changes (plan-time-off.js, "Lisbon trip"): what moves with you, what stays, the travel days, getting
// around, what waits for home and the project. The same on its card, before your yes, and on its page.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import type { Formatter } from "@/lib/format";
import { cityOf } from "@/lib/time-zones";
import { listed } from "@/routes/projects/when/words";
import { length } from "@/routes/projects/words";
import { rulesQuery } from "@/routes/rules/data";
import { paceRule } from "@/routes/rules/pace-rules";
import { useFormat } from "@/shell/format";
import type { TripFacts } from "./data";
import { atHomesTime } from "./words";

const LONGEST_LISTED = 6;

/** "Mon 21 and Wed 23", and how much is planned on them. */
function useTravelDays(
  { travel_days: days }: TripFacts,
  format: Formatter,
): [string, string] | null {
  const { data: rules = [] } = useQuery(rulesQuery);
  if (!days.length || days.length > LONGEST_LISTED) return null;
  const most = paceRule(rules, "limit_travel_day")?.parameters;
  const minutes = most?.kind === "limit_travel_day" ? most.minutes : null;
  const name = listed(days.map((day) => format.columnDay(day).name));
  const what = days.length > 1 ? "Travel days." : "A travel day.";
  return [name, minutes ? `${what} I plan ${length(minutes)} at most.` : what];
}

/** What moves and what stays, when there is another clock there. */
function clocks(trip: TripFacts, homeTime: boolean): [string, string][] {
  if (atHomesTime(trip)) return [];
  if (homeTime) return [["Moves with you", "Nothing. You keep home time there."]];
  const there = cityOf(trip.time_zone);
  return [
    ["Moves with you", `Your hours, routines and reminders, all in ${there} time.`],
    ["Stays put", "Meetings and other people's hours. You see them at their time there."],
  ];
}

export function TripRules({
  trip,
  homeTime = false,
  waits,
  project,
}: {
  trip: TripFacts;
  /** You keep home's time there. */
  homeTime?: boolean;
  /** The tasks that wait for home, or what is said of them. */
  waits: ReactNode;
  project: ReactNode;
}) {
  const format = useFormat();
  const travel = useTravelDays(trip, format);
  const rows: [string, ReactNode][] = [
    ...clocks(trip, homeTime),
    ...(travel ? [travel] : []),
    ["Where you stay", trip.base_address ?? "Not known yet, so I can't plan the way from there."],
    [
      "Getting around",
      trip.bike
        ? "By bike, on foot and by public transport."
        : "On foot and by public transport. No bike.",
    ],
    ["Waits for home", waits],
    ["Project", project],
  ];
  return (
    <dl className="p-rules">
      {rows.flatMap(([name, value]) => [
        <dt key={`${name} name`}>{name}</dt>,
        <dd key={name}>{value}</dd>,
      ])}
    </dl>
  );
}
