// The week's calendar (plan-week.js, plan-base.js): days side by side, or one day on a phone. What takes whole days is
// across the top; the rest is at its times, side by side with what is at the same time. A block is moved by dragging it,
// or by the arrows (week-drag.ts).

import { useId, useRef } from "react";

import { Column, type Drawn, Name } from "@/components/week-day";
import { useWeekMoves } from "@/components/week-drag";
import { attributes, px, type Styled } from "@/components/week-look";
import type { AcrossEntry, WeekProps } from "@/components/week-types";

export type { AcrossEntry, Band, TimedEntry, WeekDay, WeekEntry, WeekProps } from "./week-types";

// Pixels an hour takes
const HOUR = { week: 45, day: 54, few: 40 };

function AcrossTop({
  across,
  open,
  onOpen,
}: { across: AcrossEntry[] } & Pick<Drawn, "open" | "onOpen">) {
  return across.map((entry) => {
    const style: Styled = {
      // The first column is the hours'
      gridColumn: `${String(entry.first + 2)} / span ${String(entry.days)}`,
      gridRow: entry.row + 1,
      ...(entry.calendar && { "--calendar": entry.calendar }),
    };
    return (
      <button
        key={entry.id}
        {...attributes(entry, open === entry.id)}
        className={["p-allday", entry.kind, entry.done ? "done" : ""].filter(Boolean).join(" ")}
        style={style}
        title={entry.name}
        onClick={() => {
          onOpen(entry.id);
        }}
      >
        <Name entry={entry} />
      </button>
    );
  });
}

function Hours({
  start,
  end,
  scale,
  hours,
}: Pick<WeekProps, "start" | "end" | "hours"> & { scale: number }) {
  return (
    <div className="p-hours" aria-hidden="true" style={{ height: px((end - start) * scale) }}>
      {hours.map((hour) => (
        <span key={hour.at} className="num" style={{ top: px((hour.at - start) * scale) }}>
          {hour.label}
        </span>
      ))}
    </div>
  );
}

const noTimes = () => "";

/** The hours, and a column for each day, over which a block moves. */
function Columns({ scale, ...week }: WeekProps & { scale: number }) {
  const { days, start, end, open, onOpen, onMove, times = noTimes } = week;
  const help = useId();
  const columns = useRef<(HTMLElement | null)[]>([]);
  const moves = useWeekMoves({
    columns,
    days: days.length,
    room: { from: start * 60, to: end * 60 },
    scale,
    onMove: (id, at, from) => {
      const day = days[at];
      if (day) onMove?.(id, day.day, from);
    },
  });
  const { moving } = moves;
  const name = moving && days.flatMap((day) => day.entries).find((e) => e.id === moving.id)?.name;
  const said = moving && [days[moving.spot.day]?.label, times(moving.spot.from, moving.spot.to)];
  const drawn = { start, scale, open, onOpen, help, times, moves: onMove && moves };
  return (
    <>
      <Hours start={start} end={end} scale={scale} hours={week.hours} />
      {days.map((day, at) => (
        <Column
          key={day.day}
          day={day}
          at={at}
          end={end}
          landing={moving?.spot.day === at ? (name ?? "") : undefined}
          column={(element) => {
            columns.current[at] = element;
          }}
          {...drawn}
        />
      ))}
      <span id={help} hidden>
        The arrows move it: up and down by 15 minutes, left and right by a day. Enter opens it.
      </span>
      <span className="sr-only" aria-live="polite">
        {said?.join(", ")}
      </span>
    </>
  );
}

/** Seven days side by side, weekends narrower. */
export function Week(week: WeekProps) {
  const { days, across, open, onOpen } = week;
  const widths = days.map((day) => `minmax(0, ${day.weekend ? "0.72fr" : "1fr"})`);
  const style = { gridTemplateColumns: `56px ${widths.join(" ")}` };
  return (
    <section className="p-calendar" aria-label="Calendar">
      <div className="p-top">
        <div className="p-grid" style={style} aria-hidden="true">
          <div />
          {days.map((day) => (
            <div key={day.day} className={day.today ? "p-head today" : "p-head"}>
              <b>{day.name}</b>
              <span className="small muted num">{day.spare ?? "\u00a0"}</span>
            </div>
          ))}
        </div>
        <div className="p-grid p-alldays" style={style} role="group" aria-label="All day">
          <AcrossTop across={across} open={open} onOpen={onOpen} />
        </div>
      </div>
      <div className="p-grid" style={style}>
        <Columns {...week} scale={HOUR.week} />
      </div>
    </section>
  );
}

/** A few days side by side, to show what they would be like (plan-time-off.js). */
export function Days(week: Omit<WeekProps, "across">) {
  const { days } = week;
  const style = { gridTemplateColumns: `48px repeat(${String(days.length)}, minmax(0, 1fr))` };
  return (
    <div className="p-days" style={style}>
      <div />
      {days.map((day) => (
        <b key={day.day} className="small" aria-hidden="true">
          {day.name}
        </b>
      ))}
      <Columns {...week} across={[]} scale={HOUR.few} />
    </div>
  );
}

/** One day, on a phone. */
export function Day(week: WeekProps) {
  const { across, open, onOpen } = week;
  return (
    <section className="p-calendar one-day" aria-label="Calendar">
      {across.length > 0 && (
        <div className="p-day p-alldays" role="group" aria-label="All day">
          <AcrossTop across={across} open={open} onOpen={onOpen} />
        </div>
      )}
      <div className="p-day">
        <Columns {...week} scale={HOUR.day} />
      </div>
    </section>
  );
}
