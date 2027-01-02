// The time zones the browser knows, and how far apart their clocks are. Nothing here is shown but a zone's name.

/** Every time zone the browser knows, by its IANA name: "Europe/Paris". */
export function timeZones(): string[] {
  return Intl.supportedValuesOf("timeZone");
}

/** From a moment on, in milliseconds, the clocks are those of another zone: a trip begins, or is over. */
export interface Turn {
  at: number;
  zone: string;
}

export type Writer = Pick<Intl.DateTimeFormat, "format" | "resolvedOptions">;

/** Writes each moment by the clock of the zone you are in then. No zone: the device's. */
export function writerOf(
  locale: string,
  options: Intl.DateTimeFormatOptions,
  zone: string | undefined,
  turns: readonly Turn[],
): Writer {
  const first = new Intl.DateTimeFormat(locale, { ...(zone && { timeZone: zone }), ...options });
  if (!turns.length) return first;
  const later = turns.map(({ at, zone: timeZone }) => ({
    at,
    writer: new Intl.DateTimeFormat(locale, { ...options, timeZone }),
  }));
  return {
    format: (when) => {
      const moment = Number(when ?? Date.now());
      return (later.findLast(({ at }) => at <= moment)?.writer ?? first).format(moment);
    },
    resolvedOptions: () => first.resolvedOptions(),
  };
}

const MINUTE = 60_000;

/** The moment the clocks of a zone show so many minutes since midnight on a day. A skipped hour is the one after it. */
function momentThere(zone: string, day: string, minutes: number): number {
  const shown = Date.parse(`${day}T00:00:00Z`) + minutes * MINUTE;
  const ahead = (at: number) => clockMinutes(zone, new Date(at)) * MINUTE - at;
  const found = ahead(shown - ahead(shown));
  // Only in a skipped hour do they differ: the clocks were less ahead before it, which lands after it
  return shown - Math.min(found, ahead(shown - found));
}

/** The same by the clock of where you are then: a time that comes twice is the first, one jumped over is the turn. */
export function momentOf(
  zone: string,
  turns: readonly Turn[],
  day: string,
  minutes: number,
): number {
  let began = -Infinity;
  for (const [n, here] of [zone, ...turns.map((turn) => turn.zone)].entries()) {
    const ends = turns[n]?.at ?? Infinity;
    const moment = momentThere(here, day, minutes);
    if (moment < ends) return Math.max(moment, began);
    began = ends;
  }
  return began;
}

// A zone may keep another's time in winter alone
const HALF_A_YEAR = 182 * 24 * 60 * MINUTE;

/** Whether both say the same time, in summer and in winter. */
export const sameClock = (one: string, other: string, at: Date) =>
  [at, new Date(at.getTime() + HALF_A_YEAR)].every((each) => minutesAhead(one, other, each) === 0);

/** The city in a zone's name: "Lisbon" of `Europe/Lisbon`. */
export const cityOf = (zone: string) => (zone.split("/").at(-1) ?? zone).replaceAll("_", " ");

/** What the clocks of a zone show then, as if it were UTC, in minutes. */
export function clockMinutes(zone: string, at: Date): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: zone,
    year: "numeric",
    month: "numeric",
    day: "numeric",
    hour: "numeric",
    minute: "numeric",
    hourCycle: "h23",
  }).formatToParts(at);
  const part = (type: string) => Number(parts.find((each) => each.type === type)?.value);
  const [year, month, day] = [part("year"), part("month"), part("day")];
  return Date.UTC(year, month - 1, day, part("hour"), part("minute")) / 60_000;
}

/** How many minutes the clocks of `zone` are ahead of those of `other` then; fewer than none when they are behind. */
export function minutesAhead(zone: string, other: string, at: Date = new Date()): number {
  return clockMinutes(zone, at) - clockMinutes(other, at);
}
