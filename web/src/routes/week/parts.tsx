// What the Week's two tabs share: the title with the tabs, moving between weeks or days, and the swipe.

import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { type ReactNode, type TouchEvent, useRef } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { parseView } from "@/routes/views/filter";
import { useFormat } from "@/shell/format";
import { useShortcutKey } from "@/shell/shortcut-registry";
import { objectivesQuery } from "./objectives/data";
import type { ShownWeek } from "./use-week";
import { weekName } from "./words";

export type Tab = "calendar" | "objectives";

/** The calendar and the objectives of the week shown, with how many are done, once it has begun. */
export function Tabs({ shown, tab }: { shown: ShownWeek; tab: Tab }) {
  const navigate = useNavigate();
  const { day, today, first, weekOfToday } = shown;
  const { data } = useQuery(objectivesQuery(first));
  const all = data?.objectives ?? [];
  const done = all.filter((objective) => objective.state === "done").length;
  const count =
    all.length && first <= weekOfToday ? `${String(done)} of ${String(all.length)}` : undefined;
  return (
    <Segmented
      label="Week"
      segments={[
        { id: "calendar", label: "Calendar" },
        { id: "objectives", label: "Objectives", note: count },
      ]}
      value={tab}
      onChange={(id) => {
        const search = (now: object) => ({
          ...parseView({ ...now }),
          ...(id === "objectives" && { tab: "objectives" as const }),
          ...(day !== today && { day }),
        });
        void navigate({ to: "/week", search });
      }}
    />
  );
}

/** On a computer: the week's name, the tabs, its days, and moving to another. */
export function TitleBar({
  shown,
  tab,
  moves,
  children,
}: {
  shown: ShownWeek;
  tab: Tab;
  moves: WeekMoves;
  /** Its own buttons, before those that move. */
  children?: ReactNode;
}) {
  const format = useFormat();
  const { first, week, weekOfToday } = shown;
  const date = (day: string) => format.date(format.moment(day, 12 * 60));
  return (
    <div className="p-titlebar">
      <h1 aria-live="polite">{weekName(format, first, weekOfToday)}</h1>
      <Tabs shown={shown} tab={tab} />
      <p className="small muted num grow">
        {date(first)} to {date(week.at(-1) ?? first)}
      </p>
      <span className="flex flex-wrap gap-2">
        {children}
        <Moves moves={moves} step="Week" keys={tab === "calendar"} />
      </span>
    </div>
  );
}

export interface WeekMoves {
  previous: () => void;
  next: () => void;
  toToday: () => void;
}

/** Before, Today and after, with their keys. */
export function Moves({
  moves,
  step,
  keys: withKeys = false,
}: {
  moves: WeekMoves;
  step: "Week" | "Day";
  /** Next and previous move by it too, rather than in a list. */
  keys?: boolean;
}) {
  const keys = {
    previous: useShortcutKey("previous"),
    today: useShortcutKey("today"),
    next: useShortcutKey("next"),
  };
  return (
    <span className="flex gap-2">
      <Button
        small
        square
        aria-label={`${step} before`}
        aria-keyshortcuts={withKeys ? keys.previous : undefined}
        onClick={moves.previous}
      >
        <Icon name="left" />
      </Button>
      <Button small aria-keyshortcuts={keys.today} onClick={moves.toToday}>
        Today
      </Button>
      <Button
        small
        square
        aria-label={`${step} after`}
        aria-keyshortcuts={withKeys ? keys.next : undefined}
        onClick={moves.next}
      >
        <Icon name="right" />
      </Button>
    </span>
  );
}

// A swipe goes this far, in pixels, and more across than down
const SWIPE = 60;

/** Swiping left goes on, right goes back, as on the paper. */
export function Swiped({
  moves,
  className,
  children,
}: {
  moves: WeekMoves;
  className: string;
  children: ReactNode;
}) {
  const from = useRef<{ x: number; y: number } | null>(null);
  const start = (event: TouchEvent) => {
    const touch = event.touches[0];
    from.current =
      touch && event.touches.length === 1 ? { x: touch.clientX, y: touch.clientY } : null;
  };
  const end = (event: TouchEvent) => {
    const touch = event.changedTouches[0];
    const began = from.current;
    from.current = null;
    if (!touch || !began) return;
    const across = touch.clientX - began.x;
    if (Math.abs(across) < SWIPE || Math.abs(across) < 2 * Math.abs(touch.clientY - began.y))
      return;
    if (across < 0) moves.next();
    else moves.previous();
  };
  return (
    <div className={className} onTouchStart={start} onTouchEnd={end}>
      {children}
    </div>
  );
}
