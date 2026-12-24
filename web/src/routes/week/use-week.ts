// The Week's state: the day in the address, the days shown (seven, or one on a phone), and moving between them.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { useFormat } from "@/shell/format";
import { useShortcut } from "@/shell/shortcut-registry";
import { clashesOf, entriesOf, firstToOpen } from "./arrange";
import { addDays, weekOf, weekQuery } from "./data";
import type { WeekSearch } from "./search";
import { unreadOf } from "./words";

// As the styles have it (plan.css, screens.css)
const PHONE = "(max-width: 760px)";
const MINUTE = 60_000;
// The copy of your calendars (tech §2.3, D68): what is outside it isn't known
const KEPT = { back: 30, ahead: 366 };

const media = () =>
  typeof window.matchMedia === "function" ? window.matchMedia(PHONE) : undefined;

export function usePhone(): boolean {
  return useSyncExternalStore(
    (changed) => {
      const query = media();
      query?.addEventListener("change", changed);
      return () => {
        query?.removeEventListener("change", changed);
      };
    },
    () => media()?.matches ?? false,
  );
}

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

/** Going to a day, or opening one of its entries: each is a new address. */
function useMoves(search: WeekSearch, day: string, today: string, phone: boolean) {
  const navigate = useNavigate();
  const go = (next: WeekSearch) => void navigate({ to: "/week", search: next });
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
    open: (id: string) => {
      go({ ...search, open: id });
    },
    close: () => {
      go(search.day ? { day: search.day } : {});
    },
  };
  useShortcut("next", moves.next);
  useShortcut("previous", moves.previous);
  useShortcut("today", moves.toToday);
  return moves;
}

export function useWeek(search: WeekSearch) {
  const format = useFormat();
  const phone = usePhone();
  const now = useNow();
  const today = format.dayKey(now);
  const day = search.day ?? today;
  const week = weekOf(day, format.firstDayOfWeek());
  const first = week[0] ?? day;
  const query = useQuery(weekQuery(first));
  const moves = useMoves(search, day, today, phone);

  const days = phone ? [day] : week;
  const entries = useMemo(() => (query.data ? entriesOf(query.data) : []), [query.data]);
  const unread = useMemo(() => unreadOf(query.data?.calendars ?? []), [query.data]);
  const chosen = entries.find((entry) => entry.id === search.open);
  // On a computer something is always open; on a phone, only what you open
  const opened = chosen ?? (phone ? undefined : firstToOpen(entries, days, format, now));
  return {
    query,
    phone,
    now,
    today,
    day,
    days,
    week,
    weekOfToday: weekOf(today, format.firstDayOfWeek())[0] ?? today,
    entries,
    unread,
    opened,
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

export type WeekState = ReturnType<typeof useWeek>;
