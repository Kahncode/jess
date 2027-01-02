// A week as the API gives it, for the Week's tests: calendars of several accounts, events and blocks.

import type { Schemas } from "@/api/client";

export function calendar(
  id: string,
  more: Partial<Schemas["CalendarHealth"]> = {},
): Schemas["CalendarHealth"] {
  return {
    id,
    space_id: "work",
    connection_id: `connection-${id}`,
    account: `${id}@example.org`,
    name: id,
    color: "#039be5",
    main: true,
    last_read_at: "2026-12-16T07:12:00Z",
    problem: null,
    untrusted: false,
    ...more,
  };
}

/** `starts` and `ends`: two times, or two days (the second the day after the last). */
export function event(
  id: string,
  starts: string,
  ends: string,
  more: Partial<Schemas["EventWithNotes"]> = {},
): Schemas["EventWithNotes"] {
  const whole = starts.length === "2026-12-16".length;
  return {
    id,
    calendar_id: "Work",
    title: id,
    description: "",
    notes: null,
    place: "",
    starts_at: whole ? `${starts}T00:00:00Z` : starts,
    ends_at: whole ? `${ends}T00:00:00Z` : ends,
    starts_on: whole ? starts : null,
    ends_on: whole ? ends : null,
    busy: true,
    status: "confirmed",
    reply: null,
    kind: "normal",
    made_by_jess: false,
    link: null,
    author: null,
    untrusted: false,
    ...more,
  };
}

export function block(
  id: string,
  starts: string,
  ends: string,
  more: Partial<Schemas["BlockView"]> = {},
): Schemas["BlockView"] {
  return {
    id,
    item_id: `item-${id}`,
    title: id,
    done: false,
    starts_at: starts,
    ends_at: ends,
    on_date: null,
    pinned: false,
    ...more,
  };
}
