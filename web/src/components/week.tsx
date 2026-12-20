import type { CSSProperties } from "react";

/** Google events keep their own color as a tint; Jess's blocks are outlined; travel is hatched. */
export type BlockKind = "google" | "jess" | "travel";

export interface WeekBlock {
  kind: BlockKind;
  /** Hours from midnight, in the user's time zone: 9.5 is 09:30. */
  from: number;
  to: number;
  name: string;
  /** A Google event's own color, as Google sends it. */
  calendar?: string | undefined;
}

export interface WeekDay {
  name: string;
  /** How much of the day is spare, 0 to 1. */
  spare: number;
  blocks: WeekBlock[];
  /** Deep-work windows: a faint band behind. */
  windows?: { from: number; to: number }[];
  /** Time off: the whole day sunken, with its words. */
  off?: { title: string; note: string } | undefined;
}

export interface WeekProps {
  days: WeekDay[];
  /** The first hour shown, and the hours labelled, already formatted. */
  start: number;
  hours: { at: number; label: string }[];
}

const HOUR = 50;
const top = (start: number, hour: number) => `${String((hour - start) * HOUR)}px`;

function Block({ block, start }: { block: WeekBlock; start: number }) {
  const kind = block.kind === "travel" ? "trip hatch" : block.kind;
  const style: CSSProperties & { "--calendar"?: string } = {
    top: top(start, block.from),
    height: `${String((block.to - block.from) * HOUR - 2)}px`,
  };
  if (block.calendar) style["--calendar"] = block.calendar;
  return (
    <div className={`block ${kind}`} data-kind={block.kind} style={style}>
      {block.name}
    </div>
  );
}

function Day({ day, start }: { day: WeekDay; start: number }) {
  if (day.off) {
    return (
      <div className="day">
        <div className="off">
          <b>{day.off.title}</b>
          <span>{day.off.note}</span>
        </div>
      </div>
    );
  }
  return (
    <div className="day">
      {day.windows?.map((window) => (
        <div
          key={window.from}
          className="window"
          style={{
            top: top(start, window.from),
            height: `${String((window.to - window.from) * HOUR)}px`,
          }}
        />
      ))}
      {day.blocks.map((block) => (
        <Block key={`${String(block.from)}-${block.name}`} block={block} start={start} />
      ))}
    </div>
  );
}

/** The week: days side by side, with how much of each is spare. Nothing moves on it. */
export function Week({ days, start, hours }: WeekProps) {
  return (
    <section className="week" aria-label="Week">
      <div className="head muted border-l-0">Spare</div>
      {days.map((day) => (
        <div key={day.name} className="head">
          <b>{day.name}</b>
          <div
            className="slack"
            role="meter"
            aria-label={`Spare on ${day.name}`}
            aria-valuenow={Math.round(day.spare * 100)}
          >
            <i style={{ width: `${String(Math.round(day.spare * 100))}%` }} />
          </div>
        </div>
      ))}
      <div className="hours" aria-hidden="true">
        {hours.map((hour) => (
          <span key={hour.at} className="num" style={{ top: top(start, hour.at) }}>
            {hour.label}
          </span>
        ))}
      </div>
      {days.map((day) => (
        <Day key={day.name} day={day} start={start} />
      ))}
    </section>
  );
}
