// The one formatter of dates, times and amounts (D49, tech §1.16): the API sends ISO dates and plain numbers, and only
// this module writes them for people, with `Intl`, in the browser's locale or `en-<region>` when Settings overrides the
// region. ESLint refuses `Intl` and `toLocale…String` anywhere else (eslint.config.js). The words around them ("Today",
// "min ago") are Jess's, in English; the order of day and month, the clock and the currency's place follow the locale.

/** The locale formats follow: `en-<region>` with the override, else the browser's language. */
export function formatLocale(regionOverride?: string | null): string {
  return regionOverride ? `en-${regionOverride}` : navigator.language;
}

/** The device's time zone, as the app reports it to the server. */
export function deviceTimeZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** Every time zone the browser knows, by its IANA name: "Europe/Paris". */
export function timeZones(): string[] {
  return Intl.supportedValuesOf("timeZone");
}

/** What the clocks of a zone show then, as if it were UTC, in minutes. */
function clockMinutes(zone: string, at: Date): number {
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

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

interface WeekInfo {
  firstDay: number;
}

export class Formatter {
  readonly locale: string;
  readonly timeZone: string | undefined;
  private readonly dayKeys: Intl.DateTimeFormat;
  private readonly times: Intl.DateTimeFormat;
  private readonly dates: Intl.DateTimeFormat;
  private readonly listDays: Intl.DateTimeFormat;
  private readonly weekdays: Intl.DateTimeFormat;
  private readonly longDays: Intl.DateTimeFormat;
  private readonly clocks: Intl.DateTimeFormat;

  /** `timeZone`: the device's when left out. */
  constructor(locale: string, timeZone?: string) {
    this.locale = locale;
    this.timeZone = timeZone;
    const zone = timeZone ? { timeZone } : {};
    // A calendar day in the time zone, to compare days: never shown
    this.dayKeys = new Intl.DateTimeFormat("en-CA", {
      ...zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    });
    this.times = new Intl.DateTimeFormat(locale, { ...zone, hour: "2-digit", minute: "2-digit" });
    this.dates = new Intl.DateTimeFormat(locale, {
      ...zone,
      day: "2-digit",
      month: "2-digit",
      year: "2-digit",
    });
    this.listDays = new Intl.DateTimeFormat(locale, {
      ...zone,
      weekday: "short",
      day: "2-digit",
      month: "2-digit",
    });
    this.weekdays = new Intl.DateTimeFormat(locale, { ...zone, weekday: "long" });
    this.longDays = new Intl.DateTimeFormat(locale, {
      ...zone,
      weekday: "long",
      day: "2-digit",
      month: "2-digit",
    });
    // The hour and minute a clock there shows, to place an event on a day: never shown
    this.clocks = new Intl.DateTimeFormat("en-GB", {
      ...zone,
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
  }

  /** 09:00, or 9:00 AM. */
  time(at: Date | string): string {
    return this.times.format(new Date(at));
  }

  /** 14/01/27: a date with its year. */
  date(at: Date | string): string {
    return this.dates.format(new Date(at));
  }

  /**
   * The day, as a reader takes it in, from `now`: Today, Yesterday, Tomorrow, the weekday within the next six days,
   * Tue 22/12 within the year, 14/01/27 in another.
   */
  day(at: Date | string, now: Date = new Date()): string {
    const when = new Date(at);
    const days = this.daysBetween(now, when);
    if (days === 0) return "Today";
    if (days === -1) return "Yesterday";
    if (days === 1) return "Tomorrow";
    if (days > 1 && days < 7) return this.weekdays.format(when);
    return this.year(when) === this.year(now) ? this.shortDay(when) : this.date(when);
  }

  /** A day in a list, with its weekday: Tue 22/12. */
  shortDay(at: Date | string): string {
    return this.listDays.format(new Date(at));
  }

  /** The day of the week, in full: Sunday. */
  weekday(at: Date | string): string {
    return this.weekdays.format(new Date(at));
  }

  /** A day in full: Tuesday 22/12. */
  longDay(at: Date | string): string {
    return this.longDays.format(new Date(at));
  }

  /** The head of a column, for a day given as YYYY-MM-DD: Tue 22, and its letter alone, T. */
  columnDay(day: string): { name: string; letter: string; number: string } {
    const at = new Date(`${day}T12:00:00Z`);
    const write = (options: Intl.DateTimeFormatOptions) =>
      new Intl.DateTimeFormat(this.locale, { ...options, timeZone: "UTC" }).format(at);
    const number = write({ day: "numeric" });
    return {
      name: `${write({ weekday: "short" })} ${number}`,
      letter: write({ weekday: "narrow" }),
      number,
    };
  }

  /** An hour beside a day's grid: 09:00, or 9 AM where the clock has twelve. */
  hour(hour: number): string {
    const twelve = this.times.resolvedOptions().hour12;
    return new Intl.DateTimeFormat(this.locale, {
      timeZone: "UTC",
      hour: twelve ? "numeric" : "2-digit",
      ...(!twelve && { minute: "2-digit" }),
    }).format(new Date(Date.UTC(2026, 0, 1, hour)));
  }

  /** A time of day given in minutes since midnight, whatever the date: 09:30, or 9:30 AM. */
  timeOfDay(minutes: number): string {
    return new Intl.DateTimeFormat(this.locale, {
      timeZone: "UTC",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(Date.UTC(2026, 0, 1, 0, minutes)));
  }

  /** A day of the week, 0 being Monday: Mon, or Monday. */
  weekdayName(day: number, width: "short" | "long"): string {
    // 5 January 2026 is a Monday
    const at = new Date(Date.UTC(2026, 0, 5 + day));
    return new Intl.DateTimeFormat(this.locale, { timeZone: "UTC", weekday: width }).format(at);
  }

  /** What the clock shows then, in hours since midnight: 9.5 at 09:30, whatever the day lasted so far. */
  clock(at: Date | string): number {
    const [hour = 0, minute = 0] = this.clocks.format(new Date(at)).split(":").map(Number);
    return hour + minute / 60;
  }

  /**
   * The moment a clock there shows so many minutes since midnight on a day given as YYYY-MM-DD: the reverse of `clock`.
   * An hour the clocks skip is the one after it.
   */
  moment(day: string, minutes: number): Date {
    const shown = Date.parse(`${day}T00:00:00Z`) + minutes * MINUTE;
    const zone = this.timeZone ?? deviceTimeZone();
    const ahead = (at: number) => clockMinutes(zone, new Date(at)) * MINUTE - at;
    const found = ahead(shown - ahead(shown));
    // Only in a skipped hour do they differ: the clocks were less ahead before it, which lands after it
    return new Date(shown - Math.min(found, ahead(shown - found)));
  }

  /** A time zone by its name and a city in it: "Central European Time (Paris)". */
  zoneName(zone: string, at: Date = new Date()): string {
    const parts = new Intl.DateTimeFormat(this.locale, {
      timeZone: zone,
      timeZoneName: "longGeneric",
    }).formatToParts(at);
    const name = parts.find((part) => part.type === "timeZoneName")?.value ?? zone;
    const city = (zone.split("/").at(-1) ?? zone).replaceAll("_", " ");
    return name === zone || name.includes(city) ? name : `${name} (${city})`;
  }

  /** The day and the time: Today 18:00, Thursday 16:30, Tue 22/12 09:00. */
  when(at: Date | string, now: Date = new Date()): string {
    return `${this.day(at, now)} ${this.time(at)}`;
  }

  /** In the past: 2 min ago, 3 h ago, then the day and time. */
  ago(at: Date | string, now: Date = new Date()): string {
    const elapsed = now.getTime() - new Date(at).getTime();
    if (elapsed < MINUTE) return "Just now";
    if (elapsed < HOUR) return `${String(Math.floor(elapsed / MINUTE))} min ago`;
    if (elapsed < 12 * HOUR) return `${String(Math.floor(elapsed / HOUR))} h ago`;
    return this.when(at, now);
  }

  /** €30, €11.40, €1,470: no cents on a whole amount. `digits`: the most it may have. */
  amount(value: number, currency: string, digits = 2): string {
    const whole = Number.isInteger(value);
    return new Intl.NumberFormat(this.locale, {
      style: "currency",
      currency,
      // $, where the locale would write US$
      currencyDisplay: "narrowSymbol",
      minimumFractionDigits: whole ? 0 : 2,
      maximumFractionDigits: whole ? 0 : digits,
    }).format(value);
  }

  /** What models cost, in dollars: $13, $2.20, under $0.01. */
  dollars(value: number): string {
    const cents = Math.round(value * 100) / 100;
    return value > 0 && cents === 0 ? `under ${this.dollars(0.01)}` : this.amount(cents, "USD");
  }

  /** About how much something costs, in dollars: $5.30, $27, $0.013. */
  price(value: number): string {
    return this.amount(Number(value.toPrecision(2)), "USD", 3);
  }

  /** The month of a day given as YYYY-MM-DD: December. */
  month(day: string): string {
    const at = new Date(`${day}T12:00:00Z`);
    return new Intl.DateTimeFormat(this.locale, { timeZone: "UTC", month: "long" }).format(at);
  }

  /** 1.2 GB, 340 MB, 12 kB: a size as storage is sold, 1000 at a time, never under a kB. */
  size(bytes: number): string {
    const inGb = bytes >= 1e9;
    const inKb = bytes > 0 && bytes < 1e6;
    const [unit, one] = inKb ? ["kilobyte", 1e3] : ["megabyte", 1e6];
    return new Intl.NumberFormat(this.locale, {
      style: "unit",
      unit: inGb ? "gigabyte" : unit,
      maximumFractionDigits: inGb ? 1 : 0,
    }).format(inKb ? Math.ceil(bytes / one) : bytes / (inGb ? 1e9 : one));
  }

  /** A distance: `400 m`, `1.4 km`, `12 km`. */
  distance(meters: number): string {
    // Rounded first, so that nothing shows as 1,000 m
    const inKm = Math.round(meters / 50) * 50 >= 1000;
    return new Intl.NumberFormat(this.locale, {
      style: "unit",
      unit: inKm ? "kilometer" : "meter",
      maximumFractionDigits: inKm && meters < 9950 ? 1 : 0,
    }).format(inKm ? meters / 1000 : Math.round(meters / 50) * 50);
  }

  /** The first day of the week in this locale: 1 is Monday, 7 Sunday. */
  firstDayOfWeek(): number {
    const locale = new Intl.Locale(this.locale) as Intl.Locale & {
      getWeekInfo?: () => WeekInfo;
      weekInfo?: WeekInfo;
    };
    return (locale.getWeekInfo?.() ?? locale.weekInfo ?? { firstDay: 1 }).firstDay;
  }

  /** The calendar day of `at` in the time zone, as YYYY-MM-DD, to group by day. */
  dayKey(at: Date | string): string {
    return this.dayKeys.format(new Date(at));
  }

  private year(at: Date): string {
    return this.dayKey(at).slice(0, 4);
  }

  private daysBetween(from: Date, to: Date): number {
    const midnight = (key: string) => Date.parse(`${key}T00:00:00Z`);
    return Math.round((midnight(this.dayKey(to)) - midnight(this.dayKey(from))) / (24 * HOUR));
  }
}
