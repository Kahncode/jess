// The Week's state: the day in the address, the days shown (seven, or one on a phone), and moving between them.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useState } from "react";

import { usePhone } from "@/lib/phone";
import { useFormat } from "@/shell/format";
import { useShortcut } from "@/shell/shortcut-registry";
import { clashesOf, entriesOf, firstToOpen, isOn } from "./arrange";
import { addDays, weekOf, weekQuery } from "./data";
import type { WeekSearch } from "./search";
import { useMoving } from "./use-moving";
import { ghostsOf, PANES, usePlanned } from "./use-planned";
import { type Unread, unreadOf } from "./words";

const MINUTE = 60_000;
// The copy of your calendars (tech §2.3, D68): what is outside it isn't known
const KEPT = { back: 30, ahead: 366 };

/** The time, each minute: the line of now moves, and today becomes tomorrow. */
function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = setInterval(() => {
      setNow(new Date());
    }, MINUTE);
    return () => {
      clearInterval(tick);
    };
  }, []);
  return now;
}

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
  const go = (next: WeekSearch) => void navigate({ to: "/week", search: next });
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
  const { placed } = moving;
  const { travel, planning } = planned;
  const displaced = planning.view?.displaced;
  const entries = useMemo(() => {
    if (!data) return [];
    const all = entriesOf({ ...data, blocks: placed(data.blocks) });
    return [...all, ...travel, ...ghostsOf(displaced ?? [], all)];
  }, [data, placed, travel, displaced]);
  return { query, moving, entries };
}

/** Why nothing can be planned: it fails closed. */
const stoppedBy = (unread: Unread[]) =>
  unread[0] ? `${unread[0].title} I've stopped planning until I can.` : null;

export function useWeek(search: WeekSearch) {
  const format = useFormat();
  const phone = usePhone();
  const shown = useShownWeek(search);
  const { now, today, day, week } = shown;
  const moves = useMoves(search, day, today, phone);
  const planned = usePlanned(shown, { search, phone, open: moves.open });
  const { query, moving, entries } = useEntries(shown, planned);

  const days = phone ? [day] : week;
  const unread = useMemo(() => unreadOf(query.data?.calendars ?? []), [query.data]);
  const chosen = entries.find((entry) => entry.id === search.open);
  const { view } = planned.planning;
  const waiting = view !== undefined && (view.to_plan > 0 || !view.last);
  // What was read has a day more on each side of the week
  const hasBlock = entries.some((entry) => entry.kind === "jess" && isOn(entry, week, format));
  const empty = planned.planned && waiting && query.data !== undefined && !hasBlock;
  const pane = chosen ? undefined : paneOf(search, empty, phone);
  // On a computer something is always open; on a phone, only what you open
  const opened = chosen ?? (phone || pane ? undefined : firstToOpen(entries, days, format, now));
  return {
    ...shown,
    query,
    phone,
    days,
    entries,
    unread,
    opened,
    pane,
    /** The week has no block, and tasks wait for one. */
    empty,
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

/** What is open that is no entry: what a replan did, what didn't fit, or that nothing is planned. */
function paneOf(search: WeekSearch, empty: boolean, phone: boolean) {
  if (search.open === PANES.plan || search.open === PANES.left) return search.open;
  // On a phone it takes the day's place, until you go to a day
  const here = !phone || (search.open === undefined && search.day === undefined);
  return empty && here ? ("nothing" as const) : undefined;
}

export type WeekState = ReturnType<typeof useWeek>;
