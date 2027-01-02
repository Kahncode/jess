// The words of the weekly review (daily-7-review.js), written here from its typed parts. Titles may hold someone else's
// words: they are only ever text.

import type { Status } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { doneAt, plannedAt, suggestionNote, weekInWords } from "@/routes/week/objectives/words";
import { dueDay, length, ordinal } from "@/routes/projects/words";
import type { ShownPart } from "@/routes/routines/runs";
import { weekOf } from "@/routes/week/data";
import { capital } from "@/routes/rules/words";
import type { How, LooseEnd, LooseEndAnswer, Review, Scored, Suggested } from "./data";

export const HOW: Record<How, { word: string; dot: Status }> = {
  done: { word: "Done", dot: "done" },
  partly_done: { word: "Partly done", dot: "soon" },
  not_touched: { word: "Not touched", dot: "idle" },
};

export const doneOf = (objectives: readonly Scored[]) =>
  `${String(objectives.filter(({ how }) => how === "done").length)} of ${String(objectives.length)} done`;

/** "What was left out: 2 not touched, 1 partly done." */
export function leftOut(objectives: readonly Scored[]): string {
  const count = (how: How) => objectives.filter((each) => each.how === how).length;
  const said = (["not_touched", "partly_done"] as const).flatMap((how) =>
    count(how) ? [`${String(count(how))} ${HOW[how].word.toLowerCase()}`] : [],
  );
  return said.length ? `What was left out: ${said.join(", ")}.` : "Nothing was left out.";
}

function shownBy(format: Formatter, scored: Scored): string {
  const { item, how, found, done, left, times_done: times, worked_on: worked, planned } = scored;
  if (how !== found) return "You said so";
  if (done.length + left.length > 0)
    return `${String(done.length)} of ${String(done.length + left.length)} tasks`;
  if (times) return times === 1 ? "Done once" : `Done ${String(times)} times`;
  const now = new Date();
  if (how === "done") return item.done_at ? `Done ${lower(doneAt(format, item.done_at, now))}` : "";
  if (worked) return `You worked on it ${lower(format.day(worked, now))}`;
  const last = planned.at(-1);
  if (last) return `Planned ${lower(plannedAt(format, last, now))}, not started`;
  return item.estimate_min ? "It had no time" : "It has no length, so I never planned it";
}

const lower = (day: string) =>
  day.replace(/^(Today|Tomorrow|Yesterday)/, (word) => word.toLowerCase());

/** What shows what came of it, and how many weeks it has been chosen: "2 of 4 tasks. 3rd week". */
export function whyOf(format: Formatter, scored: Scored): string {
  const weeks = scored.weeks_chosen > 1 && `${ordinal(scored.weeks_chosen)} week`;
  return [shownBy(format, scored), weeks].filter(Boolean).join(". ");
}

type Said = LooseEndAnswer["answer"];

const ANSWERS: Record<Said, string> = {
  wait: "I'll wait",
  step: "Add a next step",
  done: "It's done",
  next_week: "Do it next week",
  not_next_week: "Not next week",
  leave_alone: "Leave it alone for good",
  first_step: "The first step is unclear",
  avoiding: "I'm avoiding it",
  something_else: "Something else takes over",
  said: "Tell you the number",
  give_up: "I give it up",
};

export const answerWord = (said: Said) => ANSWERS[said];
/** What you then type: the step it adds, or the number. */
const TYPED = { step: "The next step", first_step: "The first step", said: "The number" };
export const takesMore = (said: string): said is keyof typeof TYPED => said in TYPED;
export const typedLabel = (said: keyof typeof TYPED) => TYPED[said];

/** As typed, with a comma or a point. */
export const numberOf = (typed: string) => Number(typed.replace(/\s/g, "").replace(",", "."));

export function questionOf({ about, item, goal }: LooseEnd): string {
  if (about === "number") return `${item.title}: where is ${goal?.measure?.name ?? "it"} now?`;
  if (about === "no_step") return `What comes next for ${item.title}?`;
  return about === "never" ? `${item.title}: next week?` : `What is in the way of ${item.title}?`;
}

/** What Jess did on it, and what only you can do: "Done by me: fill in the form. Left for you: Take the photo." */
function preparedWords({ prepared }: LooseEnd): string {
  if (!prepared) return "";
  const left = prepared.left.map(({ title }) => title).join(", ");
  return ` Done by me: ${prepared.ready.join(", ")}.${left && ` Left for you: ${left}.`}`;
}

export function whyAsked(format: Formatter, asked: LooseEnd): string {
  const { about, never } = asked;
  if (about === "no_step") return "Nothing is left for you to do in it.";
  if (about === "number") return "Only you know this number.";
  if (!never) return preparedWords(asked).trim();
  const long = never.left_min ? ` It takes about ${length(never.left_min)}.` : "";
  const planned = never.was_planned ? "" : ", and it never had a time";
  return `Nothing happened to it since ${format.date(never.since)}${planned}.${long}${preparedWords(asked)}`;
}

export function askedBy(format: Formatter, { never }: LooseEnd): string | undefined {
  if (never?.start_by) return `Start by ${lower(dueDay(format, never.start_by))} to be in time`;
  return never?.due ? `Due ${lower(dueDay(format, never.due))}` : undefined;
}

/** What you said to it: "You said: Next is "Ask for two quotes"". */
export function saidTo({ answer, step, goal }: LooseEnd): string {
  if (!answer) return "";
  if (answer === "said")
    return goal?.value == null ? "You said it" : `It is at ${String(goal.value)}`;
  return step ? `Next is "${step.title}"` : ANSWERS[answer];
}

/** Under one suggested for next week. */
export function whySuggested(format: Formatter, suggested: Suggested): string {
  const { why, parent, weeks_chosen: weeks } = suggested;
  if (why === "not_done") return weeks ? `${ordinal(weeks + 1)} week` : "";
  if (why === "you_said") return "You just said so";
  const { item } = suggested;
  return suggestionNote(format, { item, parent, weeks_chosen: weeks });
}

export const timeLeft = (minutes: number | null) => (minutes ? length(minutes) : "No length");

/** "They take about 6 h of the 18 h free." */
export function takesWords(minutes: number, free: number | null): string {
  if (!minutes) return "";
  return `They take about ${length(minutes)}${free === null ? "" : ` of the ${length(free)} free`}.`;
}

export interface PlannedDay {
  day: string;
  what: string;
}

/** What the plan put on each day: "Mon 21/12", "Pack 08:00, Call the bank 09:00". */
export function plannedDays(format: Formatter, { plan }: Review): PlannedDay[] {
  const result = plan.run?.result;
  if (!result) return [];
  const blocks = [...result.added, ...result.moved].sort(
    (a, b) => Date.parse(a.now.starts_at) - Date.parse(b.now.starts_at),
  );
  const days = new Map<string, string[]>();
  for (const { title, now } of blocks) {
    const day = format.shortDay(now.starts_at);
    days.set(day, [...(days.get(day) ?? []), `${title} ${format.time(now.starts_at)}`]);
  }
  return [...days].map(([day, what]) => ({ day, what: what.join(", ") }));
}

/** Whether its week has a plan that stands. */
export const isPlanned = ({ plan: { run } }: Review) => run?.status === "planned" && !run.undone;

/** "4 of 5 fit."; nothing without objectives. */
export function fitWords({ next_week: { objectives } }: Review): string {
  const open = objectives.filter(({ state }) => state !== "done");
  if (!open.length) return "";
  const fit = open.filter(({ state }) => state !== "not_planned").length;
  return `${String(fit)} of ${String(open.length)} fit.`;
}

/** The week it plans, in a sentence: "next week", or "this week" when you do it late. */
export function calledOf(format: Formatter, review: Review, now: Date): string {
  const today = format.dayKey(now);
  return weekInWords(format, review.week, weekOf(today, format.firstDayOfWeek())[0] ?? today);
}

/** Under a part's name, once you came to it. */
export function subOf(review: Review, { kind }: ShownPart): string {
  if (kind === null) return "Yours";
  if (kind === "review.last_week") return doneOf(review.objectives);
  const { objectives, suggestions } = review.next_week;
  if (kind === "review.objectives")
    return `${String(objectives.length || suggestions.length)} so far`;
  if (kind !== "review.loose_ends") return "";
  const count = review.loose_ends.length;
  return count === 1 ? "1 question" : `${String(count)} questions`;
}

/** Whether a part has something to say now. */
export function isShown(review: Review, { kind, state }: ShownPart): boolean {
  if (kind === "coaching") return state !== "nothing";
  if (kind === "review.last_week") return review.objectives.length > 0;
  if (kind === "review.goals") return review.goals.length > 0;
  return kind !== "review.loose_ends" || review.loose_ends.length > 0;
}

/** What Listen reads: the part open. Of your own, each reply has its own. */
export function readOf(format: Formatter, review: Review, { kind, name }: ShownPart): string {
  if (kind === "review.last_week")
    return [
      doneOf(review.objectives),
      ...review.objectives.map(
        (each) => `${each.item.title}: ${HOW[each.how].word}. ${whyOf(format, each)}`,
      ),
    ].join("\n");
  if (kind === "review.loose_ends")
    return review.loose_ends
      .flatMap((each) => [questionOf(each), each.answer ? saidTo(each) : whyAsked(format, each)])
      .join("\n");
  const { objectives, suggestions } = review.next_week;
  if (kind === "review.objectives")
    return [name, ...[...objectives, ...suggestions].map(({ item }) => item.title)].join("\n");
  const days = plannedDays(format, review).map(({ day, what }) => `${day}: ${what}`);
  return kind === "review.plan" && days.length ? [name, ...days].join("\n") : "";
}

/** "Go on to loose ends", the name within a sentence. */
export const nameInside = (name: string) =>
  /^\p{Lu}\p{Ll}/u.test(name) ? name.charAt(0).toLowerCase() + name.slice(1) : name;

export { capital };
