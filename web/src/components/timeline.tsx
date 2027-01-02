// Items over time (plan-timeline.js): a bar each, how far it can slip, when it is due, and lines from what it comes
// after. The names at the left are the list: a screen reader and the keyboard have them, with what the drawing says in
// words; the drawing beside them is for the eyes and the mouse alone.

import type { CSSProperties } from "react";

/** Planned, done, under way, or waiting on someone. */
export type BarKind = "planned" | "done" | "active" | "waiting";

export interface TimelineRow {
  id: string;
  title: string;
  /** What the drawing says, in words: when, how much room, what it comes after. */
  said: string;
  kind: BarKind;
  /** In days since the chart's first one, by the clock: 1.5 is noon on the second. */
  from: number;
  to: number;
  /** On that day alone, at no time. */
  day?: boolean | undefined;
  /** The latest it can end, when that is later. */
  late?: number | undefined;
  /** Nearly no room, or none. */
  tight?: boolean | undefined;
  /** The day it is due. */
  due?: number | undefined;
  /** When it is, written at the chart's edge while it is outside what is shown. */
  when: string;
  /** The items it comes after. */
  after: string[];
}

export interface TimelineGroup {
  id: string;
  title: string;
  said?: string | undefined;
  due?: number | undefined;
  /** False: a heading alone, nothing to open. */
  opens: boolean;
  rows: TimelineRow[];
}

export interface TimelineProps {
  /** How many days across. */
  days: number;
  today: number;
  ticks: { at: number; label: string }[];
  groups: TimelineGroup[];
  current?: string | undefined;
  onOpen: (id: string) => void;
}

// In pixels: the links are drawn over rows of a known height, which the styles take from here
const [ROW, HEAD, GAP] = [33, 30, 6];
const SIZES = { "--row": `${String(ROW)}px`, "--head": `${String(HEAD)}px` } as CSSProperties;
// The narrowest bar, and the steps of a link, as parts of the width
const [NARROWEST, STEP] = [0.022, 0.006];

const part = (at: number, days: number) => `${String((at / days) * 100)}%`;
const shownEnd = (row: TimelineRow, days: number) => Math.max(row.to, row.from + NARROWEST * days);
const middle = (row: TimelineRow) => (row.from + row.to) / 2;

/** Before or after the days shown, if it is. */
function outside(row: TimelineRow, days: number): "before" | "after" | null {
  if (row.from >= days) return "after";
  return row.to < 0 ? "before" : null;
}

/** A link: from the end of a bar, down or up to the next one's row, into its start. */
function path(from: TimelineRow, fromY: number, to: TimelineRow, toY: number, days: number) {
  const step = STEP * days;
  const x = from.day ? middle(from) + 2 * step : shownEnd(from, days);
  const start = to.day ? middle(to) - 2 * step : to.from;
  const edge = toY > fromY ? toY - 9 : toY + 9;
  const into =
    start - x < 2 * step
      ? `H${String(start + 2 * step)}V${String(edge)}`
      : `H${String(x + step)}V${String(toY)}H${String(start)}`;
  return `M${String(x)} ${String(fromY)}${into}`;
}

function Links({ groups, days }: Pick<TimelineProps, "groups" | "days">) {
  const at = new Map<string, { row: TimelineRow; y: number }>();
  let top = 0;
  for (const group of groups) {
    group.rows.forEach((row, i) => at.set(row.id, { row, y: top + HEAD + (i + 0.5) * ROW }));
    top += HEAD + group.rows.length * ROW + GAP;
  }
  const paths = [...at.values()].flatMap(({ row, y }) =>
    row.after.flatMap((id) => {
      const before = at.get(id);
      if (!before || outside(before.row, days) || outside(row, days)) return [];
      return [{ key: `${id} ${row.id}`, d: path(before.row, before.y, row, y, days) }];
    }),
  );
  return (
    <svg
      className="p-links"
      viewBox={`0 0 ${String(days)} ${String(top)}`}
      style={{ height: top }}
      preserveAspectRatio="none"
    >
      {paths.map(({ key, d }) => (
        <path key={key} d={d} vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  );
}

/** At the end of the day it is due. */
const Due = ({ at, days }: { at: number; days: number }) =>
  at >= 0 && at < days ? <i className="p-mile due" style={{ left: part(at + 1, days) }} /> : null;

function Bar({ row, days }: { row: TimelineRow; days: number }) {
  const side = outside(row, days);
  // Nothing left to draw behind it: the bar says it
  const none = row.tight && row.late !== undefined && row.late <= row.to;
  if (side)
    return (
      <span className="p-outside num" data-side={side}>
        {row.when}
      </span>
    );
  return (
    <>
      {row.late !== undefined && row.late > row.to && (
        <i
          className={row.tight ? "p-slack tight" : "p-slack"}
          style={{ left: part(row.to, days), width: part(row.late - row.to, days) }}
        />
      )}
      {row.day ? (
        <i className="p-mile" style={{ left: part(middle(row), days) }} />
      ) : (
        <i
          className={none ? `p-bar ${row.kind} short` : `p-bar ${row.kind}`}
          style={{ left: part(row.from, days), width: part(shownEnd(row, days) - row.from, days) }}
        />
      )}
      {row.due !== undefined && <Due at={row.due} days={days} />}
    </>
  );
}

function Names({ group, current, onOpen }: { group: TimelineGroup } & Omit<Shown, "days">) {
  const name = (id: string, title: string, said: string | undefined, kind?: BarKind) => (
    <button
      type="button"
      data-row={id}
      data-kind={kind}
      title={title}
      aria-current={id === current ? "true" : undefined}
      onClick={() => {
        onOpen(id);
      }}
    >
      {title}
      {said && <span className="sr-only">. {said}</span>}
    </button>
  );
  return (
    <div className="p-names">
      <h2>{group.opens ? name(group.id, group.title, group.said) : group.title}</h2>
      <ul>
        {group.rows.map((row) => (
          <li key={row.id}>{name(row.id, row.title, row.said, row.kind)}</li>
        ))}
      </ul>
    </div>
  );
}

type Shown = Pick<TimelineProps, "days" | "current" | "onOpen">;

function Lanes({ group, days, current, onOpen }: { group: TimelineGroup } & Shown) {
  return (
    <div className="p-lanes" aria-hidden="true">
      <div className="p-lanehead">
        {group.due !== undefined && <Due at={group.due} days={days} />}
      </div>
      {group.rows.map((row) => (
        <div
          key={row.id}
          className="p-lane"
          data-current={row.id === current ? "" : undefined}
          onClick={() => {
            onOpen(row.id);
          }}
        >
          <Bar row={row} days={days} />
        </div>
      ))}
    </div>
  );
}

export function Timeline({ days, today, ticks, groups, current, onOpen }: TimelineProps) {
  return (
    <div className="p-timeline" style={SIZES}>
      <div className="p-under" aria-hidden="true">
        <i className="p-today" style={{ left: part(today, days) }}>
          <span>Today</span>
        </i>
      </div>
      <div className="p-scale" aria-hidden="true">
        {ticks.map((tick) => (
          <span key={tick.at} className="num" style={{ left: part(tick.at, days) }}>
            {tick.label}
          </span>
        ))}
      </div>
      <div className="p-groups">
        {groups.map((group) => (
          <section key={group.id} className="p-timegroup" aria-label={group.title}>
            <Names group={group} current={current} onOpen={onOpen} />
            <Lanes group={group} days={days} current={current} onOpen={onOpen} />
          </section>
        ))}
        <div className="p-over" aria-hidden="true">
          <Links groups={groups} days={days} />
        </div>
      </div>
    </div>
  );
}

const KEYS: [string, string][] = [
  ["bar", "Planned"],
  ["slack", "Can slip this far"],
  ["tight", "Nearly no room"],
  ["waiting", "Waiting on someone"],
  ["due", "Due"],
];

/** What each mark means. */
export function TimelineLegend() {
  return (
    <div className="small muted p-legend" aria-hidden="true">
      {KEYS.map(([kind, label]) => (
        <span key={kind}>
          <i className={kind === "due" ? "p-mile due" : `p-key ${kind}`} />
          {label}
        </span>
      ))}
    </div>
  );
}
