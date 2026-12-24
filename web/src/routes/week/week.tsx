// The Week (features §19b, plan-week.js): your events from every account and the blocks planned around them. On a
// computer, seven days beside what is open; on a phone, one day, and what you open over it.

import { type ReactNode, type TouchEvent, useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Icon } from "@/components/icon";
import { Day, Week } from "@/components/week";
import { useFormat } from "@/shell/format";
import { useShortcutKey } from "@/shell/shortcut-registry";
import { Details, DETAILS_ID } from "./details";
import { weekProps } from "./draw";
import { Notices } from "./notices";
import type { WeekSearch } from "./search";
import { useWeek, type WeekState } from "./use-week";
import { dayName, weekName } from "./words";

/** Before, Today and after, each with its key. */
function Moves({ week, step }: { week: WeekState; step: "Week" | "Day" }) {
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
        aria-keyshortcuts={keys.previous}
        onClick={week.previous}
      >
        <Icon name="left" />
      </Button>
      <Button small aria-keyshortcuts={keys.today} onClick={week.toToday}>
        Today
      </Button>
      <Button
        small
        square
        aria-label={`${step} after`}
        aria-keyshortcuts={keys.next}
        onClick={week.next}
      >
        <Icon name="right" />
      </Button>
    </span>
  );
}

// A swipe goes this far, in pixels, and more across than down
const SWIPE = 60;

/** Swiping left goes on, right goes back, as on the paper. */
function Swiped({
  week,
  className,
  children,
}: {
  week: WeekState;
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
    if (across < 0) week.next();
    else week.previous();
  };
  return (
    <div className={className} onTouchStart={start} onTouchEnd={end}>
      {children}
    </div>
  );
}

function useCalendar(week: WeekState) {
  const format = useFormat();
  const { entries, days, clashes, unread } = week;
  const shown = { entries, days, clashes, unsure: unread.length > 0 };
  return {
    ...weekProps(shown, format, week.now),
    open: week.opened?.id,
    onOpen: week.open,
  };
}

function Computer({ week }: { week: WeekState }) {
  const format = useFormat();
  const calendar = useCalendar(week);
  const [first = week.day] = week.week;
  const last = week.week.at(-1) ?? first;
  const thisWeek = week.weekOfToday;
  const date = (day: string) => format.date(`${day}T12:00:00`);
  return (
    <div className="p-split calendar">
      <Swiped week={week} className="p-scroller">
        <div className="p-titlebar">
          <h1 aria-live="polite">{weekName(format, first, thisWeek)}</h1>
          <p className="small muted num grow">
            {date(first)} to {date(last)}
          </p>
          <Moves week={week} step="Week" />
        </div>
        <Week {...calendar} />
      </Swiped>
      <div className="p-scroller p-pane" role="region" aria-label="Details">
        <Notices week={week} />
        {week.opened ? (
          <Details
            entry={week.opened}
            now={week.now}
            clashes={week.clashes}
            quiet={week.unread.length > 0}
          />
        ) : (
          week.query.data && <p className="muted">Nothing this week.</p>
        )}
      </div>
    </div>
  );
}

/** The week's days, to go to one. */
function Strip({ week }: { week: WeekState }) {
  const format = useFormat();
  return (
    <div className="p-strip" role="group" aria-label="Days">
      {week.week.map((day) => {
        const { letter, number } = format.columnDay(day);
        return (
          <button
            key={day}
            type="button"
            aria-pressed={day === week.day}
            aria-label={dayName(format, day)}
            onClick={() => {
              week.goTo(day);
            }}
          >
            <span>{letter}</span>
            <b className="num">{number}</b>
          </button>
        );
      })}
    </div>
  );
}

/** What is open, over the day: it takes the focus, and gives it back to what opened it. */
function Sheet({ week, children }: { week: WeekState; children: ReactNode }) {
  const { close } = week;
  const id = week.opened?.id;
  useEffect(() => {
    document.getElementById(DETAILS_ID)?.focus({ preventScroll: true });
    return () => {
      document
        .querySelector<HTMLElement>(`[data-entry="${CSS.escape(id ?? "")}"]`)
        ?.focus({ preventScroll: true });
    };
  }, [id]);
  return (
    <section
      className="p-sheet"
      aria-labelledby={DETAILS_ID}
      onKeyDown={(event) => {
        if (event.key === "Escape") close();
      }}
    >
      <Button small square action="close" aria-label="Close" onClick={close} />
      {children}
    </section>
  );
}

function Phone({ week }: { week: WeekState }) {
  const format = useFormat();
  const calendar = useCalendar(week);
  const at = `${week.day}T12:00:00`;
  return (
    <Swiped week={week} className="p-phone-day">
      <Strip week={week} />
      <Notices week={week} />
      <div className="p-titlebar">
        <div className="grow">
          <h1 aria-live="polite">{format.weekday(at)}</h1>
          <p className="small muted num">
            {format.date(at)}
            {week.day === week.today && ", today"}
          </p>
        </div>
        <Moves week={week} step="Day" />
      </div>
      <Day {...calendar} />
      {week.opened && (
        <Sheet week={week}>
          <Details
            entry={week.opened}
            now={week.now}
            clashes={week.clashes}
            quiet={week.unread.length > 0}
          />
        </Sheet>
      )}
    </Swiped>
  );
}

export function WeekScreen({ search }: { search: WeekSearch }) {
  const week = useWeek(search);
  return week.phone ? <Phone week={week} /> : <Computer week={week} />;
}
