// The words of the cards the time engine raises (daily-1-reminders.js; voice: Offline and late, Repeats and
// reminders, Failures): a reminder, on time or late, what was missed while Jess was offline, a routine that keeps
// failing. Written here from the typed card and what sits beside it, never from its text.

import type { IconName } from "@/components/actions";
import type { Formatter } from "@/lib/format";
import { partGist, partIcon } from "@/routes/imports/words";
import {
  type Card,
  isBackupFailure,
  isEnded,
  isInjection,
  isRestoreTest,
  isUncertain,
  isWeeklyReview,
} from "@/routes/inbox/data";
import { inFound } from "@/routes/inbox/effect-words";

export const REMINDER = "reminders.due";
export const MISSED = "runs.missed";
export const FAILED = "runs.failed";
const PLAN: readonly string[] = ["plan.no_fit", "plan.moves"];

type Beside = NonNullable<Card["beside"]>;
export type BesideOf<K extends Beside["kind"]> = Extract<Beside, { kind: K }>;

/** What sits beside the card, when it is of this kind. */
export function besideOf<K extends Beside["kind"]>(card: Card, kind: K): BesideOf<K> | undefined {
  const beside = card.beside;
  return beside?.kind === kind ? (beside as BesideOf<K>) : undefined;
}

const RELATIVE = new Set(["Today", "Tomorrow", "Yesterday"]);

/** Within a sentence: "today", "Tue 22/12"; or another day as `other` writes it. */
export function spokenDay(format: Formatter, at: string, other?: (at: string) => string): string {
  const day = format.day(at);
  return RELATIVE.has(day) ? day.toLowerCase() : (other?.(at) ?? day);
}

/** "14:30" today, "Tue 22/12 14:30" another day. */
export function timeOrWhen(format: Formatter, at: string): string {
  return format.day(at) === "Today" ? format.time(at) : format.when(at);
}

/** After "You asked for": "today 14:30", "Thursday 16:30". */
export function spokenWhen(format: Formatter, at: string): string {
  return `${spokenDay(format, at)} ${format.time(at)}`;
}

/** After "received": "today at 09:41", "Tue 22/12 at 09:41". */
export function spokenDayAt(format: Formatter, at: string): string {
  return `${spokenDay(format, at)} at ${format.time(at)}`;
}

/** After a comma: "at 12:00" today, "tomorrow at 12:00" another day. */
function spokenAt(format: Formatter, at: string): string {
  return format.day(at) === "Today" ? `at ${format.time(at)}` : spokenDayAt(format, at);
}

/** The line under a card's answers, for the kinds that have their own; undefined for the others. */
export function footOf(
  card: Card,
  soon: boolean,
  format: Formatter,
): { text: string; soon?: boolean } | undefined {
  if (card.kind === REMINDER && card.decide_by)
    return { text: `You asked for ${spokenWhen(format, card.decide_by)}`, soon };
  if (card.kind === MISSED && card.expires_at) {
    const several = (besideOf(card, "missed")?.things.length ?? 2) > 1;
    return {
      text: `No answer means I skip ${several ? "them" : "it"}, ${spokenAt(format, card.expires_at)}`,
    };
  }
  const agent = besideOf(card, "effect")?.asked?.agent;
  if (agent) return { text: `${agent} asked for this. No answer means no.` };
  if (besideOf(card, "home_route")) return { text: "About 5 minutes. No rush" };
  if (besideOf(card, "model") && !card.decide_by) return { text: "No rush. I look once a month" };
  if (besideOf(card, "rule")) return { text: "This is about one line of How to work with me." };
  if (besideOf(card, "work")?.state === "asks" && !card.decide_by)
    return { text: "The task waits for this. I go on with my other work." };
  const allow = besideOf(card, "allow");
  if (allow?.answers) return { text: `For ${allow.space} only. I ask this once.` };
  const cleanup = besideOf(card, "cleanup");
  if (cleanup)
    return {
      text: `No answer means I keep everything and ask again at ${format.size(cleanup.ask_again_bytes)}.`,
    };
  return undefined;
}

/** When a card is to be answered by, or the line its kind has instead. */
export function decideBy(card: Card, soon: boolean, format: Formatter) {
  const own = footOf(card, soon, format);
  if (own) return own;
  if (!card.decide_by) return { text: "No rush" };
  return { text: `Decide by ${format.when(card.decide_by)}`, soon };
}

/** How often you said yes to what Jess offers to do without asking. */
export const inARow = (yeses: number) => `You said yes ${String(yeses)} times in a row`;

/** What a card about what Jess learned is for. */
function learnedGist(card: Card): string | undefined {
  const allow = besideOf(card, "allow");
  if (allow) return inARow(allow.yeses);
  const count = besideOf(card, "label")?.items.length;
  return count ? `${String(count)} ${count === 1 ? "task" : "tasks"} would get it` : undefined;
}

/** The line under a card's title in the list, for the kinds that have their own. */
export function gistOf(card: Card, format: Formatter): string | undefined {
  if (isEnded(card)) return "Planning has stopped";
  const reminder = besideOf(card, "reminder");
  if (reminder?.late_until) return `For ${timeOrWhen(format, reminder.due_at)}. I was offline`;
  const missed = besideOf(card, "missed");
  if (missed)
    return missed.things
      .map((thing, i) =>
        i ? thing.name.charAt(0).toLowerCase() + thing.name.slice(1) : thing.name,
      )
      .join(", ");
  const cleanup = besideOf(card, "cleanup");
  if (cleanup)
    return `${format.size(cleanup.size_bytes)} of ${format.size(cleanup.limit_gb * 1e9)}`;
  const added = besideOf(card, "capture");
  if (added) return added.outside ? "From outside. Nothing is added yet" : "From your note";
  const agent = besideOf(card, "agent");
  if (agent) {
    const count = agent.items.length;
    return `${String(count)} ${count === 1 ? "thing" : "things"}, not planned yet`;
  }
  const failure = besideOf(card, "failure");
  if (failure?.last_worked_at && isBackupFailure(card))
    return `Last one ${spokenWhen(format, failure.last_worked_at)}`;
  if (failure?.next_at) return `Next try ${spokenAt(format, failure.next_at)}`;
  const part = besideOf(card, "import_part");
  if (part) return partGist(part);
  const offer = besideOf(card, "offer");
  if (offer) return `For "${offer.task.title}"`;
  const injection = besideOf(card, "injection");
  if (injection) return inFound(injection.found_in);
  if (isUncertain(card)) return "I was cut off halfway";
  return learnedGist(card);
}

/** Of Jess's work on a task: it is done, it asks, or it couldn't be done. */
const WORK_ICONS = { ready: "check", asks: "chat", stuck: "warn" } as const;

/** The icon of a card in the list, for the kinds that have their own. */
export function iconOf(card: Card): IconName | undefined {
  const part = besideOf(card, "import_part");
  if (part) return partIcon(part);
  const work = besideOf(card, "work");
  if (work) return WORK_ICONS[work.state];
  if (besideOf(card, "offer")) return "plus";
  if (card.kind === REMINDER) return "bell";
  if (card.kind.startsWith("trips.")) return "cal";
  if (card.kind === MISSED) return "history";
  if (PLAN.includes(card.kind) || besideOf(card, "rule") || isWeeklyReview(card)) return "cal";
  if (besideOf(card, "model") ?? besideOf(card, "allow")?.answers) return "sliders";
  if (
    besideOf(card, "home_route") ??
    besideOf(card, "found_connection") ??
    besideOf(card, "server")
  )
    return "plug";
  if (besideOf(card, "change")) return "edit";
  if (besideOf(card, "label") ?? besideOf(card, "allow") ?? besideOf(card, "agent")) return "plus";
  if (card.kind === FAILED || isRestoreTest(card) || isEnded(card)) return "warn";
  if (isInjection(card) || isUncertain(card)) return "warn";
  return undefined;
}

/** A card whose time in the list is when it goes on by itself, or when it broke, not a time to look now: no amber dot. */
export function quiet(card: Card): boolean {
  return [MISSED, FAILED].includes(card.kind) || isRestoreTest(card) || isEnded(card);
}
