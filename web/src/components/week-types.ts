// What the week's calendar is given (week.tsx): its days, and what is on them, already in words.

/**
 * Google's events keep their calendar's color as a tint; Jess's blocks are outlined, travel is hatched, and a ghost is
 * where a block was before something came on it. A trip (away) and time off are bands across their days.
 */
export interface WeekEntry {
  id: string;
  kind: "google" | "jess" | "travel" | "ghost" | "away" | "off";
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
  /** Not in the view open: it is still there, and takes its time. */
  faded?: boolean | undefined;
  /** You put it there: a replan leaves it. */
  pinned?: boolean | undefined;
  /** It can be dragged, or moved by the arrows. */
  movable?: boolean | undefined;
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

/** One of your windows, or the time you are off, behind what is on the day. */
export interface Band {
  id: string;
  name: string;
  /** Hours by the clock. */
  from: number;
  to: number;
  off?: boolean | undefined;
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
  /** The time left on it: "1 h 20 spare". */
  spare?: string | undefined;
  bands?: Band[] | undefined;
  /** On a trip, or off: the phone's strip marks it. */
  mark?: "trip" | "off" | undefined;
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
  /** A block was moved: to which day, YYYY-MM-DD, and its start in minutes since midnight. */
  onMove?: ((id: string, day: string, from: number) => void) | undefined;
  /** "09:00 to 10:00", from minutes since midnight, for where a block would go. */
  times?: ((from: number, to: number) => string) | undefined;
}
