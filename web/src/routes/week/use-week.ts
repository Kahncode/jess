// The Week's state: the day in the address, the days shown (seven, or one on a phone), and moving between them.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useCallback, useMemo } from "react";

import { usePhone } from "@/lib/phone";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { useShortcut } from "@/shell/shortcut-registry";
import { awayQuery } from "@/routes/trips/data";
import { clashesOf, entriesOf, type Entry, firstToOpen, isOn } from "./arrange";
import { parseView, type ViewAddress } from "@/routes/views/filter";
import { useView } from "@/routes/views/use-view";
import { useMatching } from "./matching";
import { addDays, weekOf, weekQuery } from "./data";
import { timesOff } from "./draw";
import type { WeekSearch } from "./search";
import { useMoving } from "./use-moving";
import { ghostsOf, PANES, usePlanned } from "./use-planned";
import { type Unread, unreadOf } from "./words";

// The copy of your calendars (tech §2.3, D68): what is outside it isn't known
const KEPT = { back: 30, ahead: 366 };

/** The day the address says, today without one, and the week around it. */
export function useShownWeek(search: WeekSearch) {
  const format = useFormat();
  const now = useNow();
  const today = format.dayKey(now);
  const day = search.day ?? today;
  const week = weekOf(day, format.firstDayOfWeek());
  return {
    now,
    today,
    day,
    week,
    first: week[0] ?? day,
    weekOfToday: weekOf(today, format.firstDayOfWeek())[0] ?? today,
  };
}

export type ShownWeek = ReturnType<typeof useShownWeek>;

/** Going to a day, or opening one of its entries: each is a new address. */
function useMoves(search: WeekSearch, day: string, today: string, phone: boolean) {
  const navigate = useNavigate();
  // What the week is filtered by stays from one to the next
  const viewed = parseView({ ...search });
  const go = (next: Pick<WeekSearch, "day">) =>
    void navigate({ to: "/week", search: { ...viewed, ...next } });
  const open = useCallback(
    (id: string) =>
      void navigate({ to: "/week", search: (now) => ({ ...now, tab: undefined, open: id }) }),
    [navigate],
  );
  // Without a day for today, so the address still says today tomorrow
  const goTo = (next: string) => {
    go(next === today ? {} : { day: next });
  };
  const step = phone ? 1 : 7;
  const moves = {
    goTo,
    next: () => {
      goTo(addDays(day, step));
    },
    previous: () => {
      goTo(addDays(day, -step));
    },
    toToday: () => {
      go({});
    },
    open,
    close: () => {
      go(search.day ? { day: search.day } : {});
    },
  };
  useShortcut("next", moves.next);
  useShortcut("previous", moves.previous);
  useShortcut("today", moves.toToday);
  return moves;
}

/** What is on the week: the events, the blocks where you put them, the trips, and where blocks were. */
function useEntries(shown: ShownWeek, planned: ReturnType<typeof usePlanned>) {
  const query = useQuery(weekQuery(shown.first));
  const moving = useMoving();
  const { data } = query;
  const { data: trips } = useQuery(awayQuery);
  const { placed } = moving;
  const { travel, planning, days } = planned;
  const displaced = planning.view?.displaced;
  const entries = useMemo(() => {
    if (!data) return [];
    const off = timesOff(days);
    const drawn = new Set(off.flatMap((each) => each.off.events));
    const events = data.events.filter((event) => !drawn.has(event.id));
    const all = entriesOf({ ...data, events, blocks: placed(data.blocks) });
    const away = (trips?.trips ?? []).map((trip): Entry => ({
      kind: "away",
      id: `away:${trip.id}`,
      away: trip,
    }));
    return [...away, ...off, ...all, ...travel, ...ghostsOf(displaced ?? [], all)];
  }, [data, placed, travel, displaced, trips, days]);
  return { query, moving, entries };
}

/** Why nothing can be planned: it fails closed. */
const stoppedBy = (unread: Unread[]) =>
  unread[0] ? `${unread[0].title} I've stopped planning until I can.` : null;

export function useWeek(search: WeekSearch) {
  const format = useFormat();
  const phone = usePhone();
  const navigate = useNavigate();
  const shown = useShownWeek(search);
  const { now, today, day, week } = shown;
  const moves = useMoves(search, day, today, phone);
  const planned = usePlanned(shown, { search, phone, open: moves.open });
  const { query, moving, entries } = useEntries(shown, planned);

  const days = phone ? [day] : week;
  const go = (next: ViewAddress) =>
    void navigate({ to: "/week", search: { ...next, ...(search.day && { day: search.day }) } });
  const view = useView(search, go);
  const matching = useMatching(view, entries, today);
  const unread = useMemo(() => unreadOf(query.data?.calendars ?? []), [query.data]);
  const chosen = entries.find((entry) => entry.id === search.open);
  const plan = planned.planning.view;
  const waiting = plan !== undefined && (plan.to_plan > 0 || !plan.last);
  // What was read has a day more on each side of the week
  const hasBlock = entries.some((entry) => entry.kind === "jess" && isOn(entry, week, format));
  const empty = planned.planned && waiting && query.data !== undefined && !hasBlock;
  // On a phone what you open is over the day, which stays as it is
  const pane = chosen && !phone ? undefined : paneOf(search, empty);
  // On a computer something is always open; on a phone, only what you open
  const opened = chosen ?? (phone || pane ? undefined : firstToOpen(entries, days, format, now));
  return {
    ...shown,
    query,
    phone,
    days,
    entries,
    view,
    ...matching,
    unread,
    opened,
    pane,
    planned,
    moving,
    stopped: stoppedBy(unread),
    clashes: clashesOf(entries, now).filter(({ block }) => {
      const on = format.dayKey(block.starts_at ?? now);
      return days.includes(on);
    }),
    /** Some of the days shown are outside the copy. */
    outside:
      (days[0] ?? day) < addDays(today, -KEPT.back) ||
      (days.at(-1) ?? day) > addDays(today, KEPT.ahead),
    ...moves,
  };
}

/** What is shown that is no entry: what a replan did, what didn't fit, or that the week has no block and tasks wait. */
function paneOf(search: WeekSearch, empty: boolean) {
  if (search.open === PANES.plan || search.open === PANES.left) return search.open;
  return empty ? ("nothing" as const) : undefined;
}

export type WeekState = ReturnType<typeof useWeek>;
