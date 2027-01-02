// The words of what you bring from elsewhere (daily-1-parts.js, daily-4-chats.js): what each thing becomes, how its table
// was read, and where each part is.

import type { Schemas } from "@/api/client";
import type { IconName } from "@/components/actions";
import type { FoundGroup } from "@/components/found";
import type { LeftOut } from "@/components/part-card";
import type { Status } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { howOften } from "@/routes/projects/repeats";
import { dueDay } from "@/routes/projects/words";
import { FOLLOWS, shortWhen } from "@/routes/routines/schedule";
import { count } from "@/shell/adding/words";
import { type ImportPart, type PartDetail, type PartThing, waitsForYou } from "./data";

type Becomes = NonNullable<PartThing["becomes"]>;
type Beside = Schemas["ImportPartBeside"];
type Task = Extract<Becomes, { kind: "task" }>;

const PAGES = { together: "How we work together", judging: "How to judge my tasks" };

/** What a part of each kind is called when it is asked about. */
const KINDS: Record<string, { one: string; many: string; why: string; icon: IconName }> = {
  tasks: {
    one: "task",
    many: "tasks",
    why: "The open ones, with their dates and steps.",
    icon: "check",
  },
  rules: {
    one: "line",
    many: "lines",
    why: "They go at the end of How to work with me.",
    icon: "edit",
  },
  notes: {
    one: "page",
    many: "pages",
    why: "Your words stay as you wrote them. I only moved, merged and linked.",
    icon: "book",
  },
};
const OTHER = { one: "thing", many: "things", why: "Each with what it becomes.", icon: "repeat" };
const kindOf = (kind: string) => KINDS[kind] ?? (OTHER as (typeof KINDS)[string]);

export const partIcon = ({ part_kind: kind }: Beside): IconName => kindOf(kind).icon;

/** In the Inbox's list: "41 tasks from Notion", or what the part is about. */
export function partTitle({ part_kind: kind, proposed, source, title }: Beside): string {
  return kind === "tasks" && proposed ? `${count(proposed, "task")} from ${source}` : title;
}

/** Under it: "1 question. Part 1 of 12". */
export function partGist({ questions, number, of }: Beside): string {
  const asked = questions ? `${count(questions, "question")}. ` : "";
  return `${asked}Part ${String(number)} of ${String(of)}`;
}

/** On the card: "Add these 41 tasks?", and the line under it. */
export function partQuestion(kind: string, kept: number): { title: string; why: string } {
  const { one, many, why } = kindOf(kind);
  const title =
    kept === 1 ? `Add this ${one}?` : `Add these ${kept ? `${String(kept)} ` : ""}${many}?`;
  return { title, why };
}

function taskFacts(format: Formatter, task: Task): string[] {
  const { due, repeats, priority, steps, labels, someday } = task;
  const starts = due ?? format.dayKey(new Date());
  return [
    someday ? "For someday" : "",
    repeats ? howOften(format, { rule: repeats, starts_on: starts }) : "",
    due && !repeats ? `Due ${dueDay(format, due)}` : "",
    priority ?? "",
    steps.length ? count(steps.length, "step") : "",
    labels.join(", "),
  ].filter(Boolean);
}

/** What a job, a script or a skill becomes, and when it runs. */
function workFacts(format: Formatter, becomes: Becomes): string[] {
  if (becomes.kind === "script") return ["A script"];
  if (becomes.kind === "skill") return ["A skill"];
  if (becomes.kind === "reminder") return [`A reminder, ${format.when(becomes.at)}`];
  if (becomes.kind !== "routine") return [];
  const { schedule, does } = becomes;
  const when =
    schedule.kind === "follows_hours"
      ? FOLLOWS[schedule.follows].said
      : shortWhen(format, { schedule, usual_at: null });
  return ["A routine, off until you try it", when, does];
}

/** The task there is already, when you changed it here since: both are shown. */
function yours(format: Formatter, { becomes, there }: PartThing): string[] {
  if (becomes?.kind !== "task" || !becomes.changed_in_jess || !there) return [];
  const due = there.due ? `, due ${dueDay(format, there.due)}` : "";
  return [`Yours now: ${there.title}${due}`];
}

/** What it becomes, then why. */
function noteOf(format: Formatter, thing: PartThing): string {
  const { becomes } = thing;
  const facts = becomes?.kind === "task" ? taskFacts(format, becomes) : [];
  if (becomes) facts.push(...workFacts(format, becomes));
  return [...facts, ...yours(format, thing), thing.why].join(" · ");
}

const fileName = (path: string) => path.split("/").at(-1) ?? path;

function nameOf({ becomes, paths }: PartThing): string {
  if (!becomes) return paths.map(fileName).join(", ") || "Something with no name";
  // Said by what it does: its name is one for code
  if (becomes.kind === "script" || becomes.kind === "skill") return becomes.does;
  if ("title" in becomes) return becomes.title;
  return "line" in becomes ? becomes.line : becomes.name;
}

const NOTES = { person: "People", company: "Companies", project: "Projects", note: "Notes" };

/** The heading a thing is under: its project, the page its line goes on, or what sort of page it becomes. */
function groupOf(becomes: PartThing["becomes"]): string | null {
  if (!becomes) return null;
  switch (becomes.kind) {
    case "task":
      return becomes.project ?? null;
    case "rule":
      return PAGES[becomes.page];
    case "note":
      return NOTES[becomes.page];
    case "core":
      return "The core facts";
    case "file":
      return "Files";
    default:
      return null;
  }
}

/** What Keep would make, grouped in the order they come; `left`: those Jess left out, which have a list of their own. */
export function partGroups(
  format: Formatter,
  things: readonly PartThing[],
  left: ReadonlySet<string>,
): { groups: FoundGroup[]; leftOut: LeftOut[] } {
  const shown = (thing: PartThing) => ({
    id: thing.id,
    name: nameOf(thing),
    became: noteOf(format, thing),
  });
  const groups = new Map<string | null, FoundGroup>();
  for (const thing of things) {
    if (left.has(thing.id)) continue;
    const label = groupOf(thing.becomes);
    const group = groups.get(label) ?? { id: label ?? "", label: label ?? undefined, things: [] };
    group.things.push(shown(thing));
    groups.set(label, group);
  }
  const alone = groups.get(null);
  if (alone && groups.size > 1) alone.label = "In no project";
  const leftOut = things
    .filter(({ id }) => left.has(id))
    .map((thing) => ({ ...shown(thing), nothing: thing.becomes === null }));
  return { groups: [...groups.values()], leftOut };
}

const READ_AS: Record<PartDetail["columns"][number]["read_as"], string> = {
  title: "The name of the task",
  notes: "Its notes",
  due: "The day it is due",
  repeats: "How it repeats",
  priority: "Its priority",
  labels: "Became labels",
  project: "Its project",
  steps: "Its steps",
  step_of: "The task it is a step of",
  status: "Whether it is done or paused",
  done_on: "It is done once this is filled",
};

const MOST_FILES = 3;

/** Beside the card: where it comes from and how it was read. */
export function partFacts(part: PartDetail, source: string): [string, string][] {
  const files = [...new Set(part.things.flatMap(({ paths }) => paths))];
  const read = files.length > MOST_FILES ? count(files.length, "file") : files.join(", ");
  return [
    ["What it is", part.title],
    ["From", source],
    ...(read ? [["Read in", read] as [string, string]] : []),
    ...part.columns.map(({ column, read_as: as }): [string, string] => [
      `Its "${column}"`,
      READ_AS[as],
    ]),
  ];
}

/** "3 parts wait for you, 9 come after." */
export function whatIsLeft(waiting: number, after: number): string {
  const waits = waiting === 1 ? "1 part waits for you" : `${String(waiting)} parts wait for you`;
  if (!after) return `${waits}, and none after.`;
  return `${waits}, ${String(after)} ${after === 1 ? "comes" : "come"} after.`;
}

export interface Where {
  word: string;
  dot: Status;
  why?: string | undefined;
}

/** Where a part is; `next`: it is the first of those to come. */
export function whereIs(part: ImportPart, next: boolean): Where {
  if (part.answer) return part.answer === "kept" ? { word: "Kept", dot: "done" } : SKIPPED;
  if (waitsForYou(part)) return { word: "Waiting for you", dot: "soon" };
  if (part.state === "preparing") return { word: "Working on it", dot: "active" };
  if (part.failure) return { word: "I'll try again", dot: "failed", why: part.why ?? undefined };
  return { word: next ? "Next" : "Later", dot: "idle" };
}
const SKIPPED: Where = { word: "Skipped", dot: "idle" };
