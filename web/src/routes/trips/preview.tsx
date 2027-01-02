// Three days of a trip in its time (plan-time-off.js, "In Lisbon time"): the day you leave, the next and the one you are
// back; on a phone, one of them. Before your yes, your events alone: what is planned moves only then.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";

import { Days } from "@/components/week";
import { cityOf } from "@/lib/time-zones";
import { usePhone } from "@/lib/phone";
import { entriesOf, type Entry } from "@/routes/week/arrange";
import { addDays, daysQuery, weekQuery } from "@/routes/week/data";
import { weekProps } from "@/routes/week/draw";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { awayQuery, type TripFacts } from "./data";
import { atHomesTime, daysAway } from "./words";
import { tripFormat, yourFormat } from "./zones";

const byId = <T extends { id: string }>(all: T[]) => [
  ...new Map(all.map((each) => [each.id, each])).values(),
];

/** The week from the first day, and the one that ends with the last: a trip may be long. */
function useTimes(first: string, last: string, mine: boolean) {
  const weeks = [first, addDays(last, -6)] as const;
  const one = useQuery(weekQuery(weeks[0])).data;
  const other = useQuery(weekQuery(weeks[1])).data;
  const plan = [useQuery(daysQuery(weeks[0])).data, useQuery(daysQuery(weeks[1])).data];
  const read = [one, other].flatMap((each) => each ?? []);
  const entries: Entry[] = entriesOf({
    events: byId(read.flatMap(({ events }) => events)),
    blocks: mine ? byId(read.flatMap(({ blocks }) => blocks)) : [],
    calendars: byId(read.flatMap(({ calendars }) => calendars)),
  });
  return { entries, plan: plan.flatMap((each) => each ?? []) };
}

export function TripPreview({
  trip,
  mine,
  homeTime = false,
}: {
  trip: TripFacts;
  /** One you said yes to. */
  mine: boolean;
  homeTime?: boolean;
}) {
  const device = useFormat();
  const now = useNow();
  const phone = usePhone();
  const navigate = useNavigate();
  const { data: trips } = useQuery(awayQuery);
  const yours = yourFormat(device, trips);
  const format = homeTime ? yours : tripFormat(device, trip);
  const { first, last } = daysAway(tripFormat(device, trip), trip);
  const next = addDays(first, 1);
  const all = [...new Set([first, next, last ?? addDays(first, 2)])];
  const days = phone ? [next] : all;
  const { entries, plan } = useTimes(first, last ?? addDays(first, 2), mine);
  const clear = { clashes: [], unsure: false, over: [], faded: new Set<string>() };
  const shown = { entries, days, plan, windowsBy: yours, ...clear };
  const week = weekProps(shown, format, now);
  const time = homeTime ? "home" : cityOf(trip.time_zone);
  const title = atHomesTime(trip) ? "How it would look" : `In ${time} time`;
  return (
    <section className="p-preview" aria-label={title}>
      <h2>{title}</h2>
      <Days
        {...week}
        hours={week.hours.filter((_, n) => n % 2)}
        open={undefined}
        onOpen={(open) => {
          const entry = entries.find((each) => each.id === open);
          const starts = entry?.kind === "google" ? entry.event.starts_at : null;
          const at = entry?.kind === "jess" ? entry.block.starts_at : starts;
          void navigate({ to: "/week", search: { day: format.dayKey(at ?? now), open } });
        }}
      />
    </section>
  );
}
