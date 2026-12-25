// The first plan's words (setup-onboarding-2.js): why a block comes when it does, what has no time yet, and why there is
// nothing to show.

import type { Schemas } from "@/api/client";
import { listed } from "@/routes/projects/when/words";
import type { LeftOut } from "@/routes/week/plan/data";

export type PlannedBlock = Schemas["PlannedBlock"];

/** Under a block's title; nothing when it only has the first free time. */
export function noteOf({ why, late }: PlannedBlock): string | null {
  if (late) return "Ends after its due date";
  switch (why) {
    case "overdue":
      return "It is overdue";
    case "due":
      return "It is due soon";
    case "carried_over":
      return "An objective you kept from an earlier week";
    case "objective":
      return "One of this week's objectives";
    case "needed_first":
      return "Work that matters more waits for it";
    default:
      return null;
  }
}

/** "3 more are waiting for a time: 1 didn't fit and 2 have no length yet. That can wait for the Week." */
export function waitingText(left: readonly LeftOut[]): string | null {
  if (!left.length) return null;
  const unknown = left.filter(({ why }) => why === "no_length").length;
  const full = left.length - unknown;
  const why = [
    ...(full ? [`${String(full)} didn't fit`] : []),
    ...(unknown ? [`${String(unknown)} ${unknown === 1 ? "has" : "have"} no length yet`] : []),
  ];
  const waiting =
    left.length === 1 ? "1 more is waiting" : `${String(left.length)} more are waiting`;
  return `${waiting} for a time: ${listed(why)}. That can wait for the Week.`;
}

/** Nothing to show, by the refusal's code: what is missing, and where to go on later. */
export const NOTHING: Readonly<Record<string, string>> = {
  nothing_to_plan: "There are no tasks to plan yet. Once you have some, plan them from the Week.",
  no_jess_calendar:
    "I have no calendar to put a plan in yet. Once you connect one, plan from the Week.",
  no_time_zone:
    "I don't know your time zone yet. Set it in Settings, You, then plan from the Week.",
};

export const CHANGED =
  "Something changed since I showed you the plan, so I made a new one. Nothing is in your calendar yet.";
