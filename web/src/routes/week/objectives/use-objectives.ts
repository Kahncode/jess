// The Objectives tab's state: the week shown, its objectives in their groups, the one open, ticking one, and the keys:
// next and previous open the rows in turn, done finishes the open one, open shows its page.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useState } from "react";

import { usePhone } from "@/lib/phone";
import { useOnline } from "@/routes/inbox/data";
import { useFinish } from "@/routes/projects/use-finish";
import { parseView } from "@/routes/views/filter";
import { useFormat } from "@/shell/format";
import { readAgain } from "@/shell/live";
import { useShortcut } from "@/shell/shortcut-registry";
import { addDays } from "../data";
import type { WeekSearch } from "../search";
import { type ShownWeek, useShownWeek } from "../use-week";
import { type Objective, objectivesQuery, useObjectiveWrites } from "./data";
import { groupsOf, isComing, isOver, weekInWords } from "./words";

/** Going to a week, or opening one of its objectives: each is a new address. */
function useMoves(search: WeekSearch, { day, today }: ShownWeek) {
  const navigate = useNavigate();
  const go = (next: Omit<WeekSearch, "tab">, replace = false) =>
    void navigate({
      to: "/week",
      search: { ...parseView({ ...search }), tab: "objectives", ...next },
      replace,
    });
  const goTo = (next: string) => {
    go(next === today ? {} : { day: next });
  };
  const at = search.day ? { day: search.day } : {};
  return {
    next: () => {
      goTo(addDays(day, 7));
    },
    previous: () => {
      goTo(addDays(day, -7));
    },
    toToday: () => {
      go({});
    },
    /** `replace`: this place in the history again, as moving with the keys does. */
    open: (id: string, replace = false) => {
      go({ ...at, open: id }, replace);
    },
    close: () => {
      go(at);
    },
    openPage: (id: string) => {
      void navigate({ to: "/projects/$itemId", params: { itemId: id } });
    },
  };
}

const NONE: ReadonlyMap<string, Objective["state"]> = new Map();

/** Ticking: drawn done at once, and it stays in its place while the list shows. */
function useTicking(week: string, onAsk: (id: string) => void) {
  const queryClient = useQueryClient();
  const finish = useFinish();
  const [keptIn, setKept] = useState({ week, states: NONE });
  const kept = keptIn.week === week ? keptIn.states : NONE;
  // What each becomes, until it is read again
  const [ticking, setTicking] = useState<ReadonlyMap<string, boolean>>(new Map());
  const isDone = ({ item, state }: Objective) => ticking.get(item.id) ?? state === "done";
  const toggle = async (objective: Objective) => {
    const { item, state } = objective;
    // A repeating one done this week has its next time open: ticking it again would finish that one
    if (ticking.has(item.id) || (state === "done" && item.status !== "done")) return;
    if (!kept.has(item.id)) setKept({ week, states: new Map(kept).set(item.id, state) });
    setTicking((was) => new Map(was).set(item.id, state !== "done"));
    await finish.toggle(item, () => {
      onAsk(item.id);
    });
    await readAgain(queryClient, ["objectives"]);
    setTicking((was) => new Map([...was].filter(([id]) => id !== item.id)));
  };
  return { finish, kept, isDone, toggle };
}

function useKeys(
  order: Objective[],
  shown: Objective | undefined,
  { moves, tick }: { moves: ReturnType<typeof useMoves>; tick: ReturnType<typeof useTicking> },
) {
  const step = (by: number) => {
    const next = order[(shown ? order.indexOf(shown) : -1) + by];
    if (!next) return;
    moves.open(next.item.id, true);
    const row = document.querySelector<HTMLElement>(`[data-row="${next.item.id}"]`);
    row?.querySelector<HTMLElement>(".p-name")?.focus();
    row?.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    step(1);
  });
  useShortcut("previous", () => {
    step(-1);
  });
  useShortcut("today", moves.toToday);
  useShortcut("done", () => {
    if (shown && !tick.isDone(shown)) void tick.toggle(shown);
  });
  useShortcut("open", () => {
    if (shown) moves.openPage(shown.item.id);
  });
}

export function useObjectives(search: WeekSearch) {
  const format = useFormat();
  const phone = usePhone();
  const week = useShownWeek(search);
  const query = useQuery(objectivesQuery(week.first));
  const online = useOnline();
  const called = weekInWords(format, week.first, week.weekOfToday);
  const writes = useObjectiveWrites(week.first, called);
  const moves = useMoves(search, week);
  const tick = useTicking(week.first, moves.open);
  const groups = groupsOf(query.data?.objectives ?? [], week, called, tick.kept);
  const order = groups.flatMap((group) => group.rows);
  const chosen = order.find((objective) => objective.item.id === search.open);
  // On a computer something is always open; on a phone, only what you open
  const opened = chosen ?? (phone ? undefined : order[0]);
  useKeys(order, opened, { moves, tick });
  const over = isOver(week);
  return {
    ...week,
    phone,
    query,
    online,
    called,
    writes,
    moves,
    ...tick,
    groups,
    opened,
    over,
    /** What wasn't done comes back in this week's list; a coming week's isn't made of what may still be done. */
    suggestions: over || isComing(week) ? [] : (query.data?.suggestions ?? []),
  };
}

export type Objectives = ReturnType<typeof useObjectives>;
