// What the test calls found, as the lines the page shows: what is missing first, each with its way out.

import type { Schemas } from "@/api/client";
import type { GoogleGuide } from "@/guides/google";
import type { GoogleCheck } from "@/guides/google-test";
import type { Status } from "@/components/surfaces";
import type { Finding } from "@/guides/guide";
import { JESS_CALENDAR } from "@/lib/jess-calendar";
import type { Connection } from "@/routes/connect/data";
import type { Checked, CheckFound } from "@/routes/connect/use-checks";

export interface FoundLine extends Finding {
  id: GoogleCheck;
  ok: boolean;
  /** It works, but look at it. */
  status?: Status;
  /** Signing in again fixes it. */
  again: boolean;
  /** The guide's step that fixes it; null when it works, or nothing there would. */
  step: number | null;
}

const CHECKS: readonly GoogleCheck[] = [
  "calendars",
  "jessCalendar",
  "travel",
  "mail",
  "drafts",
  "labels",
  "sending",
  "organizing",
  "autoReply",
  "files",
  "meetNotes",
  "readingFiles",
  "filingFiles",
  "folders",
  "contacts",
];
const NUMBERS = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"];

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

/** Sending left off: nothing is missing, whatever Google would allow. */
function leftOff({ could, granted }: NonNullable<Checked["sending"]>): Omit<FoundLine, "id"> {
  const line = { ok: true, again: false, step: null };
  if (could === "no")
    return {
      ...line,
      text: "I can't send mail",
      note: "You left it off. I tried, and Google refused",
    };
  if (could === "not_verified")
    return {
      ...line,
      status: "soon",
      text: "I couldn't check that Google stops me from sending",
      note: "You left it off, so I never send, whatever Google allows",
    };
  return {
    ...line,
    status: "soon",
    again: granted,
    text: "Google would let me send mail",
    note: granted
      ? "You left it off, so I never do. Sign in again, and Google no longer allows it"
      : "You left it off, so I never do, though Google counts it in what you allowed",
  };
}

const UNKNOWN: Record<GoogleCheck, string> = {
  calendars: "I couldn't read your calendars just now",
  jessCalendar: `I couldn't write to the ${JESS_CALENDAR} calendar just now`,
  travel: "I couldn't check travel time just now",
  mail: "I couldn't read your mail just now",
  drafts: "I couldn't write a draft just now",
  labels: "I couldn't use my labels just now",
  sending: "I couldn't check sending just now",
  organizing: "I couldn't check labels and archiving just now",
  autoReply: "I couldn't check automatic replies just now",
  files: "I couldn't use your Drive just now",
  meetNotes: "I couldn't read your notes from Google Meet just now",
  readingFiles: "I couldn't read your Drive just now",
  filingFiles: "I couldn't use your Drive just now",
  folders: "I couldn't look for your folders just now",
  contacts: "I couldn't read your contacts just now",
};

export function linesOf(
  { test }: GoogleGuide,
  { found, jessCalendar, sending }: Checked,
  connection: Connection,
  ahead: number | null,
): FoundLine[] {
  const passedFinding = (id: GoogleCheck): Finding => {
    const passed = test.checks[id];
    if (id === "calendars") return { ...passed, note: calendarsNote(connection, ahead) };
    if (id === "jessCalendar") return jessCalendarFinding(jessCalendar, passed);
    if (id === "mail" && found.drafts) return { text: "I can read your mail" };
    return passed;
  };
  const line = (id: GoogleCheck, problem: CheckFound): FoundLine => {
    if (problem === "unknown") {
      const note = "Google didn't answer as it should. Test again in a few minutes.";
      return { id, ok: false, again: false, step: null, text: UNKNOWN[id], note };
    }
    if (problem === "folder_lost") {
      const note = "It was deleted, or this account can't open it. See What I see in Drive.";
      const text = "I can't find a folder you picked";
      return { id, ok: false, again: false, step: null, text, note };
    }
    if (problem !== null) {
      const { text, note, step, again = false } = test.problems[problem];
      return { id, ok: false, again, step, text, note };
    }
    if (id === "sending" && sending && !sending.chosen) return { id, ...leftOff(sending) };
    const said = passedFinding(id);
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
