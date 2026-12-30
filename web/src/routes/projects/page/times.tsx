// A repeating item's times (plan-item-1-repeat.js): its open ones first, a late one marked, each on a schedule with
// Move this one and Skip this one; then the past ones, the latest first. Several on one day are under that day. Moving
// one leaves the others where they are.

import { type SubmitEvent, useState } from "react";

import { Button } from "@/components/button";
import { Dot, Warning } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import {
  clock,
  dayAndTime,
  isLate,
  lastDone,
  lateBy,
  type Occurrence,
  onDay,
  type Series,
  severalADay,
  shortRepeat,
  whenOf,
} from "../repeats";
import { readRule } from "../repeat-rule";
import { useTimeWrites } from "../time-writes";
import type { More } from "./more";
import { Field } from "./panels";

const FAILED = "That didn't go through. Try again.";

/** The open ones, the soonest first, then the others, the latest first. */
function ordered(occurrences: readonly Occurrence[]): Occurrence[] {
  const open = occurrences.filter((o) => o.status === "open");
  const past = occurrences.filter((o) => o.status !== "open");
  return [
    ...open.sort((a, b) => a.due_at.localeCompare(b.due_at)),
    ...past.sort((a, b) => b.due_at.localeCompare(a.due_at)),
  ];
}

interface Context {
  format: Formatter;
  series: Series;
  /** The first open one not late. */
  next: Occurrence | undefined;
  anyLate: boolean;
  last: string | null;
}

/** The day a done one was done: its due day when that isn't known. */
const doneDay = (format: Formatter, occurrence: Occurrence) =>
  occurrence.done_at ? format.dayKey(occurrence.done_at) : occurrence.due_on;

/** What is said under a time: "Late. It stays until you do it", "Next", "Missed", "Done on 20/12/24", or after it's
 * done, "Done, 3 months after it was due". */
function noteOf(occurrence: Occurrence, { format, series, next, anyLate, last }: Context): string {
  if (occurrence.status === "missed") return "Missed";
  if (occurrence.status === "skipped") return "Skipped";
  if (occurrence.status === "done") {
    const day = doneDay(format, occurrence);
    if (series.kind === "after_done") {
      const late = lateBy(occurrence.due_on, day);
      return late ? `Done, ${late} after it was due` : "Done";
    }
    return day === occurrence.due_on ? "Done" : `Done on ${onDay(format, day)}`;
  }
  if (isLate(format, occurrence))
    return series.if_missed === "skip"
      ? "Late. Skipped when the next one comes"
      : "Late. It stays until you do it";
  const moved =
    occurrence.exception === "moved"
      ? `Moved from ${dayAndTime(format, occurrence.scheduled_on, occurrence.scheduled_time)}`
      : "";
  if (occurrence !== next) return moved;
  if (series.kind === "after_done" && last) return `Counted from ${onDay(format, last)}`;
  const own = severalADay(series) ? "at its own time" : "on its own date";
  return [anyLate ? `The next one, ${own}` : "Next", moved].filter(Boolean).join(". ");
}

function Note({ text }: { text: string }) {
  if (text.startsWith("Late"))
    return (
      <span className="small inline-flex items-center gap-2">
        <Dot status="soon" />
        {text}
      </span>
    );
  return text ? <span className="small muted">{text}</span> : null;
}

interface TimeRowProps {
  occurrence: Occurrence;
  /** Its time; after it's done, a done one's is the day it was done. */
  when: string;
  /** Its time alone, under its day. */
  underDay: string | null;
  note: string;
  /** On a schedule, an open one can be moved or skipped alone. */
  movable: boolean;
  onMove: (occurrence: Occurrence) => void;
  onSkip: (occurrence: Occurrence) => void;
}

function TimeRow({ occurrence, when, underDay, note, movable, onMove, onSkip }: TimeRowProps) {
  const open = occurrence.status === "open";
  return (
    <div className="p-next">
      <span>
        <span className="num">{underDay ?? (open && !movable ? `About ${when}` : when)}</span>
        <br />
        <Note text={note} />
      </span>
      {open && movable && (
        <span className="flex flex-wrap gap-2">
          <Button
            small
            aria-label={`Move this one: ${when}`}
            onClick={() => {
              onMove(occurrence);
            }}
          >
            Move this one
          </Button>
          <Button
            small
            aria-label={`Skip this one: ${when}`}
            onClick={() => {
              onSkip(occurrence);
            }}
          >
            Skip this one
          </Button>
        </span>
      )}
    </div>
  );
}

/** The rows in order, those of one day in a row together, each part of the list apart. */
function byDay(rows: readonly Occurrence[]): Occurrence[][] {
  const groups: Occurrence[][] = [];
  for (const row of rows) {
    const [first] = groups.at(-1) ?? [];
    const together =
      first?.due_on === row.due_on && (first.status === "open") === (row.status === "open");
    if (together) groups.at(-1)?.push(row);
    else groups.push([row]);
  }
  return groups;
}

export function TimesPart({ item, more }: { item: Detail; more: More }) {
  const format = useFormat();
  const writes = useTimeWrites();
  const [failed, setFailed] = useState(false);
  const series = item.repeat.series;
  if (!series) return null;
  const rows = ordered(item.repeat.occurrences);
  const open = rows.filter((o) => o.status === "open");
  const context: Context = {
    format,
    series,
    next: open.find((o) => !isLate(format, o)),
    anyLate: open.some((o) => isLate(format, o)),
    last: lastDone(format, item.repeat.occurrences),
  };
  const skip = (occurrence: Occurrence) => {
    setFailed(false);
    const next = open.find((o) => o.id !== occurrence.id && o.due_at > occurrence.due_at) ?? null;
    writes.skip(occurrence, next).catch(() => {
      setFailed(true);
    });
  };
  const movable = series.kind === "schedule";
  const row = (occurrence: Occurrence, underDay: boolean) => (
    <TimeRow
      key={occurrence.id}
      occurrence={occurrence}
      when={
        !movable && occurrence.status === "done"
          ? onDay(format, doneDay(format, occurrence))
          : whenOf(format, occurrence)
      }
      underDay={
        underDay && occurrence.due_time !== null ? clock(format, occurrence.due_time) : null
      }
      note={noteOf(occurrence, context)}
      movable={movable}
      onMove={more.moveOne}
      onSkip={skip}
    />
  );
  return (
    <section className="p-section" aria-label="Times">
      <div className="flex items-center gap-2">
        <h2 className="grow">Times</h2>
        <span className="small muted">{shortRepeat(format, series)}</span>
      </div>
      {failed && <Warning>{FAILED}</Warning>}
      <div>
        {byDay(rows).map((group) => {
          const [first] = group;
          if (!first) return null;
          if (group.length === 1 || !movable) return group.map((one) => row(one, false));
          const day = onDay(format, first.due_on);
          return (
            <div key={first.id} className="p-day" role="group" aria-label={day}>
              <h3 className="num">{day}</h3>
              {group.map((one) => row(one, true))}
            </div>
          );
        })}
      </div>
    </section>
  );
}

/** "The others stay on Sundays", for a weekly one; "The others keep their dates" otherwise. */
function others(format: Formatter, series: Series | null): string {
  const rule = series?.rule ? readRule(series.rule) : null;
  if (
    series &&
    !severalADay(series) &&
    rule?.unit === "weeks" &&
    rule.every === 1 &&
    rule.days.length < 2
  ) {
    const [day] = rule.days;
    const name =
      day === undefined
        ? format.weekday(`${series.starts_on}T12:00:00`)
        : format.weekdayName(day, "long");
    return `The others stay on ${name}s.`;
  }
  return severalADay(series) ? "The others keep their times." : "The others keep their dates.";
}

export function MoveOnePanel({
  item,
  occurrence,
  more,
}: {
  item: Detail;
  occurrence: Occurrence;
  more: More;
}) {
  const format = useFormat();
  const writes = useTimeWrites();
  const [day, setDay] = useState(occurrence.due_on);
  const [time, setTime] = useState(occurrence.due_time?.slice(0, 5) ?? "");
  const [failed, setFailed] = useState(false);
  const close = () => {
    more.setPanel(null);
  };
  const move = (event: SubmitEvent) => {
    event.preventDefault();
    setFailed(false);
    writes.move(occurrence.id, day, time ? `${time}:00` : null).then(close, () => {
      setFailed(true);
    });
  };
  return (
    <form className="card" aria-label="Move this one" onSubmit={move}>
      <h3>Move this one</h3>
      <p className="muted">
        {whenOf(format, occurrence)}. {others(format, item.repeat.series)}
      </p>
      <div className="p-fields flex flex-wrap gap-2">
        <Field label="Day" type="date" short value={day} autoFocus onValue={setDay} />
        <Field label="Time" type="time" short required={false} value={time} onValue={setTime} />
      </div>
      {failed && <Warning>{FAILED}</Warning>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" action="plan">
          Move it
        </Button>
        <Button action="close" onClick={close}>
          Leave it
        </Button>
      </div>
    </form>
  );
}
