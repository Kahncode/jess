// The hours of a week as they are drawn and changed (features §7): times of day in minutes, ranges moved and resized in
// steps of half an hour, and overlapping ones laid out so each name stays readable. The mouse, a finger and the keyboard
// all go through `moved` and `resized`, so they give the same week.

/** Minutes since midnight. */
export interface Range {
  from: number;
  /** 1440: the day's end. */
  to: number;
}

export const DAY_MINUTES = 24 * 60;
/** What a drag snaps to, and a key moves by. */
export const STEP = 30;
/** No shorter by dragging. */
const LEAST = 60;

/** "09:30:00" as minutes; an end at "00:00" is the day's end. */
export function minutesOf(time: string, end = false): number {
  const [hours = 0, minutes = 0] = time.split(":").map(Number);
  const total = hours * 60 + minutes;
  return end && total === 0 ? DAY_MINUTES : total;
}

/** As the API and a time field take it: "09:30", the day's end being "00:00". */
export function timeText(minutes: number): string {
  const two = (value: number) => String(value).padStart(2, "0");
  return `${two(Math.floor(minutes / 60) % 24)}:${two(minutes % 60)}`;
}

const snap = (minutes: number, step = STEP) => Math.round(minutes / step) * step;
const between = (value: number, least: number, most: number) =>
  Math.max(least, Math.min(most, value));

/** Moved by so many minutes, its length kept, within `room`. */
export function moved(range: Range, by: number, room: Range, step = STEP): Range {
  const length = range.to - range.from;
  const from =
    by === 0 ? range.from : between(snap(range.from + by, step), room.from, room.to - length);
  return { from, to: from + length };
}

/** Its end moved by so many minutes, within `room`. */
export function resized(range: Range, by: number, room: Range): Range {
  if (by === 0) return range;
  const least = Math.min(range.from + LEAST, range.to, room.to);
  return { from: range.from, to: between(snap(range.to + by), least, room.to) };
}

/** Where a range may go among the others of its window that day, which it never meets nor passes. */
export function roomFor(range: Range, others: readonly Range[], shown: Range): Range {
  const before = others.filter((each) => each.to <= range.from).map((each) => each.to);
  const after = others.filter((each) => each.from >= range.to).map((each) => each.from);
  return { from: Math.max(shown.from, ...before), to: Math.min(shown.to, ...after) };
}

const overlap = (a: Range, b: Range) => a.from < b.to && b.from < a.to;

/** The ranges of a day with this one in it, in place of those it meets. */
export function withRange(ranges: readonly Range[], added: Range): Range[] {
  return [...ranges.filter((each) => !overlap(each, added)), added].sort((a, b) => a.from - b.from);
}

/** How a range is drawn among those at the same time. */
export interface Place {
  /** Drawn over so many others, each a little further in. */
  depth: number;
  /** Its name at its foot, as something is drawn over its top. */
  low: boolean;
  /** Side by side, when one over the other would hide a name: its place from 0, of `lanes`. */
  lane: number;
  lanes: number;
}

// What a name and its times need, uncovered, and a name alone on one line
const NAME = 90;

/** Whether what is drawn over it leaves its top or its foot free; null when neither. */
function free(range: Range, over: readonly Range[]): "top" | "foot" | null {
  const need = Math.min(NAME, range.to - range.from);
  const isFree = (band: Range) => !over.some((each) => overlap(each, band));
  if (isFree({ from: range.from, to: range.from + need })) return "top";
  return isFree({ from: range.to - need, to: range.to }) ? "foot" : null;
}

interface Placed<T> {
  item: T;
  place: Place;
}

/** Those that overlap, one over the other, the longest underneath; null when a name would be hidden. */
function nested<T extends Range>(group: readonly T[]): Placed<T>[] | null {
  const placed: Placed<T>[] = [];
  for (const [at, item] of group.entries()) {
    const spot = free(
      item,
      group.slice(at + 1).filter((each) => overlap(item, each)),
    );
    if (!spot) return null;
    const under = placed.filter((each) => overlap(item, each.item));
    const depth = Math.max(-1, ...under.map((each) => each.place.depth)) + 1;
    placed.push({ item, place: { depth, low: spot === "foot", lane: 0, lanes: 1 } });
  }
  return placed;
}

/** In as few lanes side by side as leave every name readable: one, when they can all be one over the other. */
function inLanes<T extends Range>(group: readonly T[]): Placed<T>[] {
  const lanes: { items: T[]; placed: Placed<T>[] }[] = [];
  for (const item of group) {
    const found = lanes.find((lane) => {
      const placed = nested([...lane.items, item]);
      if (placed) Object.assign(lane, { items: [...lane.items, item], placed });
      return placed !== null;
    });
    if (!found) lanes.push({ items: [item], placed: nested([item]) ?? [] });
  }
  return lanes.flatMap(({ placed }, lane) =>
    placed.map(({ item, place }) => ({ item, place: { ...place, lane, lanes: lanes.length } })),
  );
}

/** Each range of a day with its place, in the order given. */
export function arrange<T extends Range>(ranges: readonly T[]): Placed<T>[] {
  const groups: T[][] = [];
  let end = -1;
  for (const item of [...ranges].sort((a, b) => a.from - b.from || b.to - a.to)) {
    const group = groups.at(-1);
    if (group && item.from < end) group.push(item);
    else groups.push([item]);
    end = Math.max(end, item.to);
  }
  return groups
    .flatMap((group) => inLanes(group))
    .sort((a, b) => ranges.indexOf(a.item) - ranges.indexOf(b.item));
}

// Drawn while nothing is outside them
const USUAL: Range = { from: 8 * 60, to: 22 * 60 };
const TWO_HOURS = 120;

/** The hours drawn: 08:00 to 22:00, or more when a range is outside them, from an even hour to another. */
export function shownHours(ranges: readonly Range[]): Range {
  const from = Math.min(USUAL.from, ...ranges.map((each) => each.from));
  const to = Math.max(USUAL.to, ...ranges.map((each) => each.to));
  return {
    from: Math.floor(from / TWO_HOURS) * TWO_HOURS,
    to: Math.ceil(to / TWO_HOURS) * TWO_HOURS,
  };
}
