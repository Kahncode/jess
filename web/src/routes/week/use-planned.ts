// What is planned on the week shown: its trips, its windows and the time left, what an appointment pushed aside, and the
// replan under way or just done.

import { useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useRef } from "react";

import { rulesQuery } from "@/routes/rules/data";
import { settingsQuery } from "@/shell/queries";
import { useSay } from "@/shell/undo-context";
import type { Entry } from "./arrange";
import { addDays, daysQuery, type PlanDay, tripsQuery } from "./data";
import { longDays } from "./plan/over";
import { usePlan } from "./plan/use-plan";
import type { WeekSearch } from "./search";
import type { ShownWeek } from "./use-week";
import type { Displaced } from "./plan/data";

/** What opens beside the week that is no entry of it. */
export const PANES = {
  /** What the last replan did. */
  plan: "plan",
  /** What didn't fit. */
  left: "left",
} as const;

const NO_DAYS: PlanDay[] = [];

/** Where the blocks pushed aside were, as far as what came leaves it free. */
export function ghostsOf(displaced: readonly Displaced[], entries: readonly Entry[]): Entry[] {
  const busy = entries.flatMap((entry) =>
    entry.kind === "google" && entry.event.busy ? [entry.event] : [],
  );
  return displaced.flatMap(({ by, blocks }) =>
    blocks.flatMap(({ block_id: block, title, was, now }): Entry[] => {
      const [from, to] = [Date.parse(was.starts_at), Date.parse(was.ends_at)];
      const taken = busy.filter(
        (event) => Date.parse(event.starts_at) < to && Date.parse(event.ends_at) > from,
      );
      const until = Math.min(to, ...taken.map((event) => Date.parse(event.starts_at)));
      if (until <= from) return [];
      const ends_at = new Date(until).toISOString();
      const ghost = { block, title, starts_at: was.starts_at, ends_at, now: now.starts_at, by };
      return [{ kind: "ghost", id: `ghost:${block}`, ghost }];
    }),
  );
}

/** Opens what a replan did: at once when it was asked here, else only where nothing else is open. */
function useReplans(search: WeekSearch, phone: boolean, open: (id: string) => void) {
  const say = useSay();
  const asked = useRef(false);
  const free = !phone && (search.open === undefined || search.open in PANES);
  const onPlanned = useCallback(() => {
    if (asked.current || free) open(PANES.plan);
    else say("Your week is planned");
    asked.current = false;
  }, [free, open, say]);
  const planning = usePlan({ onPlanned });
  return {
    ...planning,
    replan: () => {
      asked.current = true;
      planning.replan();
    },
    keepToLimit: (day: string) => {
      asked.current = true;
      planning.keepToLimit(day);
    },
  };
}

export function usePlanned(
  shown: ShownWeek,
  { search, phone, open }: { search: WeekSearch; phone: boolean; open: (id: string) => void },
) {
  const { first, weekOfToday } = shown;
  const { data: trips } = useQuery(tripsQuery(first));
  const { data: days = NO_DAYS } = useQuery(daysQuery(first));
  const { data: settings } = useQuery(settingsQuery);
  const planning = useReplans(search, phone, open);
  const { data: rules } = useQuery(rulesQuery);
  const over = useMemo(
    () => longDays(planning.view?.over_limit ?? [], rules ?? []),
    [planning.view, rules],
  );
  const travel = useMemo(
    () =>
      (trips ?? []).flatMap((trip): Entry[] =>
        trip.starts_at ? [{ kind: "travel", id: trip.id, trip }] : [],
      ),
    [trips],
  );
  const until = addDays(weekOfToday, 7 * (settings?.planning_weeks ?? 1));
  return {
    planning,
    travel,
    days,
    /** The days planned over your limit, and why. */
    over,
    /** A replan plans this week. */
    planned: weekOfToday <= first && first < until,
  };
}
