// What was checked of a meeting agreed by email (daily-1-mail.js, features §14): your calendars at that time, and where
// its length comes from when the emails don't say.

import type { Schemas } from "@/api/client";
import { type BesidePart, CHECKED, UNCHECKED } from "@/routes/inbox/recipient-words";
import { length } from "@/routes/projects/words";

type Meeting = Schemas["MeetingChecked"];

const BASIS: Record<Meeting["length_from"], string> = {
  said: "",
  usual: ", as your last meetings with them",
  default: ", as the emails don't say",
};

function calendar(free: boolean | null): string {
  if (free === null) return UNCHECKED;
  return free ? "Free, and no such event yet" : "Something else is on then, but no such event yet";
}

/** The parts about its guest with what was checked of the meeting, first in the one "What I checked". */
export function withMeeting(
  parts: BesidePart[],
  meeting: Meeting | null | undefined,
): BesidePart[] {
  if (!meeting) return parts;
  const rows: [string, string][] = [
    ["Your calendar", calendar(meeting.free)],
    ["Length", `${length(meeting.minutes)}${BASIS[meeting.length_from]}`],
  ];
  const others = parts.filter(({ title }) => title !== CHECKED);
  const ofGuest = parts.find(({ title }) => title === CHECKED)?.rows ?? [];
  return [...others, { title: CHECKED, rows: [...rows, ...ofGuest] }];
}
