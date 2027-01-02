// The words of what came of something you added (daily-5-capture.js, After a note and Shared from Android).

import type { Formatter } from "@/lib/format";
import { length } from "@/routes/projects/words";
import type { Capture, Review } from "@/shell/adding/queries";
import { type Around, count, details } from "@/shell/adding/words";

export type Thing = Review["things"][number];

const SOURCES: Record<Capture["source"], string> = {
  typed: "your note",
  voice: "your note",
  pasted: "what you pasted",
  picture: "your picture",
  shared: "what you shared",
  mail: "an email",
  file: "your file",
  meeting: "the notes of a meeting",
};
export const sourceOf = ({ source }: Capture) => SOURCES[source];

/** "Today, 09:40". */
export const addedWhen = (format: Formatter, { created_at: at }: Capture) =>
  `${format.day(at)}, ${format.time(at)}`;

const VOICE = "Your voice note";
const OUTSIDE: Record<Capture["source"], string> = {
  typed: "Your note",
  voice: VOICE,
  pasted: "What you pasted",
  picture: "What the picture says",
  shared: "What you shared",
  mail: "An email",
  file: "Your file",
  meeting: "Notes of a meeting",
};
/** Over the words it comes from: "Your voice note, today 09:40". */
export function sourceLine(format: Formatter, capture: Capture): string {
  const day = format.day(capture.created_at);
  const said = /^\p{L}+$/u.test(day) ? day.toLowerCase() : day;
  return `${OUTSIDE[capture.source]}, ${said} ${format.time(capture.created_at)}`;
}

/** The words themselves: its text, or of a picture, those each thing was read from. */
export const saidIn = ({ capture, things }: Pick<Review, "capture" | "things">) =>
  capture.text ?? things.map(({ reading }) => reading.said).join("\n");

export const isAsked = ({ questions }: Thing) => questions.length > 0;
export const isProposed = ({ outcome }: Thing) => outcome === "proposed";
/** Added, or there already, with nothing left to ask. */
export const isSettled = (thing: Thing) => thing.item !== null && !isAsked(thing);
export const isNothing = ({ outcome }: Thing) => outcome === "nothing";
/** Listed under Added: also what Jess made nothing of, so that it can be put right. A source's is folded (said.tsx). */
export const isListed = (thing: Thing) => isSettled(thing) || (isNothing(thing) && !thing.passage);

/** "5 things from your note", "3 things in what you shared". */
export function reviewTitle({ capture, things }: Review): string {
  const found = things.filter(
    (thing) => !["skipped", "offered"].includes(thing.outcome) && !isNothing(thing),
  ).length;
  const name = things.find(({ passage }) => passage)?.passage?.name;
  const source = name ? `"${name}"` : sourceOf(capture);
  if (!found) return `Nothing to add from ${source}`;
  return `${count(found, "thing")} ${capture.outside ? "in" : "from"} ${source}`;
}

const NUMBERS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
const spelled = (many: number) => NUMBERS[many] ?? String(many);
const some = (many: number, one: string, more: string) =>
  many ? `${spelled(many)} ${many === 1 ? one : more}` : null;

/** "Three are added, two need you.", or that nothing is until you say so. */
export function reviewCounts(things: readonly Thing[]): string {
  if (things.some(isProposed)) return "Nothing is added until you say so.";
  const words = [
    some(things.filter(isSettled).length, "is added", "are added"),
    some(things.filter(isAsked).length, "needs you", "need you"),
  ]
    .filter(Boolean)
    .join(", ");
  return words && `${words.charAt(0).toUpperCase()}${words.slice(1)}.`;
}

const KINDS: Record<Thing["reading"]["what"], string> = {
  task: "Task",
  project: "Project",
  waiting: "Waiting",
  someday: "For someday",
  note: "Note",
  nothing: "",
};

/** What it was read as, before there is anything: "Task · 5 min · due Fri 18/12". */
export function foundWords({ reading }: Thing, { format, items }: Around): string {
  const { wait, estimate_min: takes, due } = reading;
  const project = items.find(({ id }) => id === reading.project_id)?.title ?? reading.new_project;
  return [
    wait ? `Waiting on ${wait.who}` : KINDS[reading.what],
    project,
    takes ? length(takes) : null,
    due ? `due ${format.day(`${due}T12:00:00`)}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** What it is now: "Ski week · 10 min · Today 16:00", "Added to the boiler quotes". */
export function becameWords(thing: Thing, around: Around): string {
  const { item, outcome, reading } = thing;
  if (outcome === "remembered") return "Noted";
  if (!item) return "Nothing to do in it, so I added nothing";
  if (outcome === "matched") {
    if (reading.what === "note") return `Added to ${item.title}`;
    return item.title === reading.title ? "Already there" : `Already there: ${item.title}`;
  }
  if (outcome === "unsorted") return "Kept as you said it";
  if (item.status === "waiting" && item.wait) return `Waiting on ${item.wait.who}`;
  const kind = item.preset === "project" ? "Project" : null;
  const aside =
    item.status === "paused" ? KINDS[reading.what === "note" ? "note" : "someday"] : null;
  return [kind, aside, details(item, around)].filter(Boolean).join(" · ");
}

/** Its name: the item's, once there is one of its own. */
export const nameOf = ({ item, outcome, reading }: Thing) =>
  item && outcome !== "matched" ? item.title : reading.title;
