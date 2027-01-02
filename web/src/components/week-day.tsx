// One day of the week's calendar: your windows behind, what is on it at its times, where a block that moves would go,
// and the line of now.

import { Icon } from "@/components/icon";
import type { Spot, WeekMoving } from "@/components/week-drag";
import { attributes, px, type Styled } from "@/components/week-look";
import type { TimedEntry, WeekDay, WeekEntry } from "@/components/week-types";

// What an entry needs, in pixels, to show more than its name
const HEIGHT = { least: 18, oneLine: 34, time: 42, short: 58 };

export function Name({ entry }: { entry: WeekEntry }) {
  return (
    <span className="p-label">
      {entry.done && <Icon name="check" />}
      {entry.pinned && <Icon name="tack" />}
      {entry.clash && <Icon name="warn" />}
      {entry.name}
    </span>
  );
}

export interface Drawn {
  start: number;
  scale: number;
  open: string | undefined;
  onOpen: (id: string) => void;
  /** Left out: nothing moves. */
  moves?: WeekMoving | undefined;
  /** The id of the words that say how to move a block by the keys. */
  help?: string | undefined;
  times: (from: number, to: number) => string;
}

/** Its height, and how much of it that leaves to write. */
function sizeOf(hours: number, scale: number) {
  const height = Math.max(hours * scale - 2, HEIGHT.least);
  return { height, size: height < HEIGHT.oneLine ? "one" : height < HEIGHT.short ? "mid" : "" };
}

const classes = (entry: WeekEntry, size: string) =>
  ["p-event", entry.kind, size, entry.done ? "done" : "", entry.kind === "travel" ? "hatch" : ""]
    .filter(Boolean)
    .join(" ");

function Timed({
  entry,
  day,
  start,
  scale,
  open,
  onOpen,
  moves,
  help,
}: { entry: TimedEntry; day: number } & Drawn) {
  const { height, size } = sizeOf(entry.to - entry.from, scale);
  const share = 100 / entry.lanes;
  const style: Styled = {
    top: px((entry.from - start) * scale),
    height: px(height),
    left: `calc(${String(share * entry.lane)}% + 3px)`,
    width: `calc(${String(share)}% - 6px)`,
    ...(entry.calendar && { "--calendar": entry.calendar }),
  };
  const movable = entry.movable ? moves : undefined;
  const spot: Spot = {
    day,
    from: Math.round(entry.from * 60),
    to: Math.round(entry.to * 60),
  };
  return (
    <button
      {...attributes(entry, open === entry.id)}
      className={classes(entry, size)}
      style={style}
      title={`${entry.name}, ${entry.time}`}
      data-movable={movable ? true : undefined}
      data-moving={movable?.moving?.id === entry.id ? true : undefined}
      aria-describedby={movable ? help : undefined}
      {...movable?.handlers(entry.id, spot)}
      onClick={() => {
        if (movable?.wasDragged()) return;
        onOpen(entry.id);
      }}
    >
      <Name entry={entry} />
      {height >= HEIGHT.time && <span className="p-time num">{entry.time}</span>}
    </button>
  );
}

/** Where the block that moves would go. */
function Landing({ spot, name, start, scale, times }: { spot: Spot; name: string } & Drawn) {
  const { height, size } = sizeOf((spot.to - spot.from) / 60, scale);
  return (
    <div
      className={`p-event jess landing ${size}`}
      aria-hidden="true"
      style={{ top: px((spot.from / 60 - start) * scale), height: px(height) }}
    >
      <span className="p-label">{name}</span>
      {height >= HEIGHT.time && <span className="p-time num">{times(spot.from, spot.to)}</span>}
    </div>
  );
}

export interface ColumnProps extends Drawn {
  day: WeekDay;
  /** Its place among the days shown, from 0. */
  at: number;
  end: number;
  /** The name of the block that moves over it. */
  landing: string | undefined;
  column: (element: HTMLElement | null) => void;
}

export function Column({ day, at, end, landing, column, ...drawn }: ColumnProps) {
  const { start, scale, moves } = drawn;
  const style: Styled = { height: px((end - start) * scale), "--hour": px(scale) };
  const now = day.now !== undefined && day.now >= start && day.now <= end ? day.now : undefined;
  return (
    <div
      ref={column}
      className={day.muted ? "p-col muted-day" : "p-col"}
      role="group"
      aria-label={[day.label, day.today && "today", day.spare].filter(Boolean).join(", ")}
      style={style}
    >
      {day.bands?.map((band) => {
        const [from, to] = [Math.max(band.from, start), Math.min(band.to, end)];
        const place = { top: px((from - start) * scale), height: px((to - from) * scale) };
        return (
          from < to && (
            <div
              key={band.id}
              className={band.off ? "p-blocked" : "p-window"}
              title={band.name}
              style={place}
            />
          )
        );
      })}
      {day.entries.map((entry) => (
        <Timed key={entry.id} entry={entry} day={at} {...drawn} />
      ))}
      {moves?.moving && landing !== undefined && (
        <Landing spot={moves.moving.spot} name={landing} {...drawn} />
      )}
      {now !== undefined && <div className="p-now" style={{ top: px((now - start) * scale) }} />}
    </div>
  );
}
