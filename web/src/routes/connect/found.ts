// What the test calls found, as the lines the page shows: what is missing first, each with its way out.

import type { Schemas } from "@/api/client";
import type { GoogleCheck, GoogleGuide } from "@/guides/google";
import type { Finding } from "@/guides/guide";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import type { Connection } from "@/routes/connect/data";
import type { Checked, CheckFound } from "@/routes/connect/use-checks";

export interface FoundLine extends Finding {
  id: GoogleCheck;
  ok: boolean;
  /** Signing in again fixes it. */
  again: boolean;
  /** The guide's step that fixes it; null when it works, or nothing there would. */
  step: number | null;
}

const CHECKS: readonly GoogleCheck[] = ["calendars", "jessCalendar", "travel", "contacts"];
const NUMBERS = ["No", "One", "Two", "Three", "Four"];

const counted = (n: number, word: string) => `${String(n)} ${word}${n === 1 ? "" : "s"}`;

function calendarsNote(connection: Connection, ahead: number | null): string {
  const calendars = counted(connection.calendars.filter(({ jess }) => !jess).length, "calendar");
  return ahead === null
    ? calendars
    : `${calendars}, ${counted(ahead, "event")} in the next 12 months`;
}

function jessCalendarFinding(setup: Schemas["JessCalendarSetup"] | null, passed: Finding): Finding {
  if (setup?.state === "elsewhere")
    return {
      text: `The ${JESS_CALENDAR} calendar is in your other account`,
      note: "One is enough: all your planned tasks go there",
    };
  const how = setup?.state === "made" ? "I created it" : "I found it";
  return { ...passed, note: `${how}, added an event and removed it` };
}

const UNKNOWN: Record<GoogleCheck, string> = {
  calendars: "I couldn't read your calendars just now",
  jessCalendar: `I couldn't write to the ${JESS_CALENDAR} calendar just now`,
  travel: "I couldn't check travel time just now",
  contacts: "I couldn't read your contacts just now",
};

export function linesOf(
  { test }: GoogleGuide,
  { found, jessCalendar }: Checked,
  connection: Connection,
  ahead: number | null,
): FoundLine[] {
  const line = (id: GoogleCheck, problem: CheckFound): FoundLine => {
    if (problem === "unknown") {
      const note = "Google didn't answer as it should. Test again in a few minutes.";
      return { id, ok: false, again: false, step: null, text: UNKNOWN[id], note };
    }
    if (problem !== null) {
      const { text, note, step, again = false } = test.problems[problem];
      return { id, ok: false, again, step, text, note };
    }
    const passed = test.checks[id];
    const said =
      id === "calendars"
        ? { ...passed, note: calendarsNote(connection, ahead) }
        : id === "jessCalendar"
          ? jessCalendarFinding(jessCalendar, passed)
          : passed;
    return { id, ok: true, again: false, step: null, ...said };
  };
  const lines = CHECKS.flatMap((id) => {
    const problem = found[id];
    return problem === undefined ? [] : [line(id, problem)];
  });
  return [...lines.filter(({ ok }) => !ok), ...lines.filter(({ ok }) => ok)];
}

/** "It works", or how much is missing. */
export function titleOf(lines: readonly FoundLine[]): string {
  const missing = lines.filter(({ ok }) => !ok).length;
  if (!missing) return "It works";
  return `${NUMBERS[missing] ?? String(missing)} ${missing === 1 ? "thing is" : "things are"} missing`;
}
