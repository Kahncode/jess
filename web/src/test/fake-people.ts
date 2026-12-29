// People as the API gives them, for the tests of a task and of the Brain.

import type { Schemas } from "@/api/client";

/** The same hours on each weekday, in their time zone. */
export const hoursOf = (
  time_zone: string,
  starts: string,
  ends: string,
): Schemas["PersonHours"] => ({
  time_zone,
  hours: { weekly: [0, 1, 2, 3, 4].map((day) => ({ day, starts, ends })), dates: [] },
});

export const person = (
  id: string,
  more: Partial<Schemas["PersonView"]> = {},
): Schemas["PersonView"] => ({
  id,
  name: id,
  page: null,
  company: null,
  addresses: [],
  hours: null,
  hours_said_on: null,
  claimed_hours: null,
  last_contact: null,
  keep_in_touch: null,
  ...more,
});
