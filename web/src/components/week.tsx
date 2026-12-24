// The week's calendar (plan-week.js, plan-base.js): days side by side, or one day on a phone. What takes whole days is
// across the top; the rest is at its times, side by side with what is at the same time.

import type { CSSProperties } from "react";

import { Icon } from "@/components/icon";

/** Google's events keep their calendar's color as a tint; Jess's blocks are outlined. */
export interface WeekEntry {
  id: string;
  kind: "google" | "jess";
  name: string;
  /** "09:00 to 10:00", written under its name when there is room. */
  time: string;
  /** The whole of it, for a screen reader: its name, when, and what its look says. */
  label: string;
  /** A Google calendar's own color, as Google sends it. */
  calendar?: string | undefined;
  done?: boolean | undefined;
  /** Of a calendar that can't be read now: it may have changed since. */
  stale?: boolean | undefined;
  /** A block at the same time as an event. */
  clash?: boolean | undefined;
}

export interface TimedEntry extends WeekEntry {
  /** Hours by the clock: 9.5 is 09:30. */
  from: number;
  to: number;
  /** Its place among those at the same time, from 0, of `lanes`. */
  lane: number;
  lanes: number;
}

export interface AcrossEntry extends WeekEntry {
  /** The first day it is on, from 0, and how many of them. */
  first: number;
  days: number;
  row: number;
}

export interface WeekDay {
  /** YYYY-MM-DD. */
  day: string;
  /** "Mon 14". */
  name: string;
  /** "Monday 14/12", for a screen reader. */
  label: string;
  today?: boolean | undefined;
  weekend?: boolean | undefined;
  /** The time now, in hours, on today. */
  now?: number | undefined;
  /** Nothing can be planned on it for now: its blocks are drawn as unsure. */
  muted?: boolean | undefined;
  entries: TimedEntry[];
}

export interface WeekProps {
  days: WeekDay[];
  across: AcrossEntry[];
  /** The hours drawn, and those labelled, already formatted. */
  start: number;
  end: number;
  hours: { at: number; label: string }[];
  /** The entry open beside the calendar. */
  open?: string | undefined;
  onOpen: (id: string) => void;
}

// Pixels an hour takes, and what an entry needs to show more than its name
const HOUR = { week: 45, day: 54 };
const HEIGHT = { least: 18, oneLine: 34, time: 42, short: 58 };

type Styled = CSSProperties & Record<`--${string}`, string>;
const px = (value: number) => `${String(value)}px`;

const attributes = (entry: WeekEntry, open: boolean) => ({
  type: "button" as const,
  "aria-label": entry.label,
  "aria-current": open ? true : undefined,
  "data-stale": entry.stale ? true : undefined,
  "data-clash": entry.clash ? true : undefined,
  "data-entry": entry.id,
});

function Name({ entry }: { entry: WeekEntry }) {
  return (
    <span className="p-label">
      {entry.done && <Icon name="check" />}
      {entry.clash && <Icon name="warn" />}
      {entry.name}
    </span>
  );
}

interface Drawn {
  start: number;
  scale: number;
  open: string | undefined;
  onOpen: (id: string) => void;
}

function Timed({ entry, start, scale, open, onOpen }: { entry: TimedEntry } & Drawn) {
  const height = Math.max((entry.to - entry.from) * scale - 2, HEIGHT.least);
  const size = height < HEIGHT.oneLine ? "one" : height < HEIGHT.short ? "mid" : "";
  const share = 100 / entry.lanes;
  const style: Styled = {
    top: px((entry.from - start) * scale),
    height: px(height),
    left: `calc(${String(share * entry.lane)}% + 3px)`,
    width: `calc(${String(share)}% - 6px)`,
    ...(entry.calendar && { "--calendar": entry.calendar }),
  };
  const className = ["p-event", entry.kind, size, entry.done ? "done" : ""].filter(Boolean);
  return (
    <button
      {...attributes(entry, open === entry.id)}
      className={className.join(" ")}
      style={style}
      title={`${entry.name}, ${entry.time}`}
      onClick={() => {
        onOpen(entry.id);
      }}
    >
      <Name entry={entry} />
      {height >= HEIGHT.time && <span className="p-time num">{entry.time}</span>}
    </button>
  );
}

function AcrossTop({
  across,
  open,
  onOpen,
}: { across: AcrossEntry[] } & Omit<Drawn, "start" | "scale">) {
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

function Column({ day, end, ...drawn }: { day: WeekDay; end: number } & Drawn) {
  const { start, scale } = drawn;
  const style: Styled = { height: px((end - start) * scale), "--hour": px(scale) };
  const now = day.now !== undefined && day.now >= start && day.now <= end ? day.now : undefined;
  return (
    <div
      className={day.muted ? "p-col muted-day" : "p-col"}
      role="group"
      aria-label={day.today ? `${day.label}, today` : day.label}
      style={style}
    >
      {day.entries.map((entry) => (
        <Timed key={entry.id} entry={entry} {...drawn} />
      ))}
      {now !== undefined && <div className="p-now" style={{ top: px((now - start) * scale) }} />}
    </div>
  );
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

/** Seven days side by side, weekends narrower. */
export function Week({ days, across, start, end, hours, open, onOpen }: WeekProps) {
  const widths = days.map((day) => `minmax(0, ${day.weekend ? "0.72fr" : "1fr"})`);
  const style = { gridTemplateColumns: `56px ${widths.join(" ")}` };
  const drawn = { start, scale: HOUR.week, open, onOpen };
  return (
    <section className="p-calendar" aria-label="Calendar">
      <div className="p-top">
        <div className="p-grid" style={style} aria-hidden="true">
          <div />
          {days.map((day) => (
            <div key={day.day} className={day.today ? "p-head today" : "p-head"}>
              <b>{day.name}</b>
            </div>
          ))}
        </div>
        <div className="p-grid p-alldays" style={style} role="group" aria-label="All day">
          <AcrossTop across={across} open={open} onOpen={onOpen} />
        </div>
      </div>
      <div className="p-grid" style={style}>
        <Hours start={start} end={end} scale={HOUR.week} hours={hours} />
        {days.map((day) => (
          <Column key={day.day} day={day} end={end} {...drawn} />
        ))}
      </div>
    </section>
  );
}

/** One day, on a phone. */
export function Day({ days, across, start, end, hours, open, onOpen }: WeekProps) {
  const drawn = { start, scale: HOUR.day, open, onOpen };
  return (
    <section className="p-calendar one-day" aria-label="Calendar">
      {across.length > 0 && (
        <div className="p-day p-alldays" role="group" aria-label="All day">
          <AcrossTop across={across} open={open} onOpen={onOpen} />
        </div>
      )}
      <div className="p-day">
        <Hours start={start} end={end} scale={HOUR.day} hours={hours} />
        {days.map((day) => (
          <Column key={day.day} day={day} end={end} {...drawn} />
        ))}
      </div>
    </section>
  );
}
