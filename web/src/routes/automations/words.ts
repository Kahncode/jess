// What Automations says, in the voice's words (voice-patterns.md, Repeats and reminders): what one does, when, how
// its runs went, why it is paused, and why a change was refused. Dates and times come from the formatter (D49).

import { ApiError } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { type Automation, isMade, type Repair, type Run, troubleOf } from "./data";

/** Its name inside a sentence: "Pause the invoice check", "Pause when the parcel ships". */
export function inSentence(automation: Automation): string {
  const { name } = automation;
  // A routine's name is as you wrote it
  if (isMade(automation)) return name;
  const lower = Boolean(automation.routine) || name.startsWith("When ");
  return lower ? `${name.slice(0, 1).toLowerCase()}${name.slice(1)}` : name;
}

/** The day and time of a moment from now, for a sentence: "at 14:30" today, "on Fri 18/12 at 09:00" later. */
function at(format: Formatter, moment: string, now: Date): string {
  const day = format.day(moment, now);
  if (day === "Today") return `at ${format.time(moment)}`;
  return `${day === "Tomorrow" ? "tomorrow" : `on ${format.shortDay(moment)}`} at ${format.time(moment)}`;
}

/** How long a pause lasts: "until Mon 04/01", or "until you resume it". */
export function untilWords(format: Formatter, until: string | null): string {
  return until === null ? "until you resume it" : `until ${format.shortDay(until)}`;
}

/** What it waits for and until when: "when Dentist ends, or on Fri 18/12 at 09:00 at the latest". */
function whenItComes(format: Formatter, automation: Automation, now: Date): string {
  const next = automation.next_at ?? null;
  const what = automation.waits?.said ?? "what it waits for comes";
  return next ? `when ${what}, or ${at(format, next, now)} at the latest` : `when ${what}`;
}

/** Why nothing may come for now: the calendar of the event it waits for can't be read. */
function cannotRead(automation: Automation): string {
  return automation.waits?.unread ? " I can't read it right now, so I'm waiting." : "";
}

/** An email nobody answered yet: "If nobody answers by then, a follow-up is in your Inbox on Fri 18/12 at 09:00". */
function watches(format: Formatter, automation: Automation, now: Date): string {
  if (automation.paused) return "Waits for an answer. While it is paused, nobody is asked again.";
  const next = automation.next_at ?? null;
  const when = next ? ` ${at(format, next, now)}` : "";
  return `Waits for an answer. If none comes, I put an email that asks again in your Inbox${when}, for you to send.`;
}

/** What it does, as Jess says it. */
export function whatItDoes(format: Formatter, automation: Automation, now = new Date()): string {
  const next = automation.next_at ?? null;
  switch (automation.kind) {
    case "routine":
      if (isMade(automation))
        return "I go through its parts, one after the other, and tell you when there is something to see.";
      return "Runs by itself at its times. When a run has something for you, it is in your Inbox.";
    case "condition":
      return `Tells you ${inSentence(automation)}.${cannotRead(automation)}`;
    case "follow_up":
      if (automation.follow_id) return watches(format, automation, now);
      return `Puts it in your Inbox ${whenItComes(format, automation, now)}.${cannotRead(automation)}`;
    case "reminder":
      if (automation.paused) return "Puts it in your Inbox once I'm back on the task.";
      if (automation.waits)
        return `Puts it in your Inbox ${whenItComes(format, automation, now)}.${cannotRead(automation)}`;
      return next ? `Puts it in your Inbox ${at(format, next, now)}.` : "Puts it in your Inbox.";
  }
}

/** Why it is paused, under its name in the list: "Until Mon 04/01". */
export function pausedWords(format: Formatter, automation: Automation): string | null {
  const { paused } = automation;
  if (!paused) return null;
  if (paused.by === "item") return "Paused on its task";
  if (paused.by === "space") return "Its space is paused";
  if (paused.by === "time_off")
    return paused.until === null
      ? "You are off"
      : `You are off until ${format.shortDay(paused.until)}`;
  return paused.until === null ? "Until you resume it" : `Until ${format.shortDay(paused.until)}`;
}

/** The line under its name in the list. */
export function subLine(format: Formatter, automation: Automation): string | null {
  const trouble = troubleOf(automation);
  if (trouble) return trouble.state === "mending" ? "I'm fixing it" : "One part needs your answer";
  if (automation.group === "not_on_yet") return "Try it once to turn it on";
  if (automation.group === "failed") return "Its last run didn't work";
  return pausedWords(format, automation);
}

/** When it runs, the first of its facts. */
export function whenWords(format: Formatter, automation: Automation, now = new Date()): string {
  const paused = automation.paused ?? null;
  const next = automation.next_at ?? null;
  if (automation.group === "running_now") return "Now";
  if (automation.group === "not_on_yet") return "Once you've tried it";
  if (paused) {
    const words = pausedWords(format, automation) ?? "";
    return paused.by === "itself"
      ? `Paused ${words.toLowerCase()}, and nothing is caught up`
      : words;
  }
  if (next === null) return automation.starts_on ?? "When it happens";
  const when = format.when(next, now);
  return automation.kind === "reminder" ? `${when}. It comes even if I was offline then` : when;
}

const RESULTS: Record<NonNullable<Run["result"]>, string> = {
  deliver: "Something for you",
  silent: "Nothing to say",
  progress: "Moved something forward",
  failed: "Didn't work",
  needs_you: "Needs you",
};
const ENDED: Record<Exclude<Run["status"], "finished">, string> = {
  running: "Running",
  interrupted: "Stopped before the end",
  skipped: "Skipped: nothing had changed",
  blocked: "Blocked: something it needs is missing",
  missed: "Missed: I was offline then",
  stopped: "You stopped it",
};

/** How one run went: "Tried once. Nothing to say". */
function runWords(run: Run): string {
  const words = run.status === "finished" ? RESULTS[run.result ?? "silent"] : ENDED[run.status];
  return run.trigger === "test_fire" ? `Tried once. ${words}` : words;
}

/** When something happened: its time today, its day before. */
function happenedAt(format: Formatter, at: string, now = new Date()): string {
  const day = format.day(at, now);
  return day === "Today" ? format.time(at) : day;
}

const TRIES = ["first", "second", "third"];

function repairWords({ state, tries }: Repair): string {
  const nth = TRIES[Math.max(tries, 1) - 1] ?? "last";
  if (state === "mending") return `Fixing it, ${nth} try`;
  if (state === "mended") return `Fixed it, ${nth} try`;
  if (state === "stuck") return `${nth.slice(0, 1).toUpperCase()}${nth.slice(1)} try failed`;
  return "I couldn't work on it then";
}

export interface Happened {
  key: string;
  when: string;
  words: string;
  cost: string;
}

/** Its last runs, and what broke in them with what came of it, the latest first. */
export function whatHappened(format: Formatter, { runs, repairs }: Automation): Happened[] {
  const ran = runs.map((run) => ({
    key: run.id,
    at: run.started_at,
    words: runWords(run),
    cost: run.status === "missed" ? "" : format.dollars(run.cost),
  }));
  const broke = repairs.flatMap((repair) => [
    {
      key: `${repair.id} after`,
      at: repair.ended_at ?? repair.broke_at,
      words: repairWords(repair),
      cost: format.dollars(repair.cost),
    },
    { key: repair.id, at: repair.broke_at, words: "Broke", cost: "" },
  ]);
  return [...broke, ...ran]
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .map(({ at, ...rest }) => ({ ...rest, when: happenedAt(format, at) }));
}

const REFUSED: Record<string, string> = {
  routine_running: "It's running now, so its times can't change until it ends.",
  already_skipped: "Its next one is skipped already.",
  no_next_time: "It has no next time.",
  move_refused:
    "That time doesn't fit: it must be later than now, before the one after, and not in a pause.",
  in_the_past: "A pause lasts until a day after today.",
  not_paused: "It isn't paused any more.",
  routine_off: "It isn't on yet: try it first.",
  nothing_in_it: "Every part of it is off, so there is nothing to run. Turn one on first.",
  condition_fired: "It has happened already, so there's nothing left to pause.",
};

/** Why a change was refused, as said. */
export function refusal(error: unknown): string {
  const code = error instanceof ApiError ? (error.code ?? "") : "";
  return REFUSED[code] ?? "That didn't go through. Try again.";
}
