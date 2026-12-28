// The time zones the browser knows, and how far apart their clocks are. Nothing here is shown but a zone's name.

/** Every time zone the browser knows, by its IANA name: "Europe/Paris". */
export function timeZones(): string[] {
  return Intl.supportedValuesOf("timeZone");
}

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
