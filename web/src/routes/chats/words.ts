// The words of Chats (voice.md): a chat's state in the list, what Jess is at, how a reply ended, what it took.

import type { Schemas } from "@/api/client";
import type { Status } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { plainText } from "@/lib/markdown";
import { written } from "@/lib/markers";
import type { Changed, Chat, Listed, Message, Model, Work } from "./data";

export const STATES: Record<NonNullable<Listed["state"]>, { word: string; dot: Status }> = {
  question: { word: "Needs an answer", dot: "soon" },
  needs_yes: { word: "Needs your yes", dot: "soon" },
  replying: { word: "Replying", dot: "active" },
  stopped: { word: "Stopped", dot: "idle" },
  failed: { word: "Couldn't answer", dot: "failed" },
  interrupted: { word: "Cut off", dot: "idle" },
};

export const gistOf = (format: Formatter, chat: Listed) => plainText(written(format, chat.gist));

const DOING: [RegExp, string][] = [
  [/^plan_replan$/, "Planning your week"],
  [/^(plan|blocks)_/, "Looking at your plan"],
  [/^(calendar|day)/, "Reading your calendar"],
  [/^(settings|rules)_/, "Reading your rules"],
  [/^(items|labels|spaces)_/, "Going through your tasks"],
];

/** What Jess is at while it replies. */
export const doing = (tool: string | null) =>
  DOING.find(([kind]) => tool !== null && kind.test(tool))?.[1] ?? "Working on it";

/** Why a reply isn't an answer; null when it is one. */
export function endedWords({ ended, reason }: Pick<Message, "ended" | "reason">): string | null {
  if (ended === "failed") return reason?.words ?? "I couldn't answer this.";
  if (ended === "stopped") return "Stopped by you";
  return ended === "interrupted" ? "I was offline before I finished this." : null;
}

/** What it cost: never nothing when it cost something. */
export function costWords(format: Formatter, dollars: number): string {
  return dollars > 0 && dollars < 0.01
    ? `under ${format.amount(0.01, "USD")}`
    : format.amount(Math.round(dollars * 100) / 100, "USD");
}

function lasted(seconds: number): string {
  const whole = Math.max(1, Math.round(seconds));
  if (whole >= 60) return `${String(Math.round(whole / 60))} min`;
  return whole === 1 ? "1 second" : `${String(whole)} seconds`;
}

/** Behind Show work: each step, then how long it took and its cost. */
export function workSteps(format: Formatter, { tools, seconds, cost }: Work): string[] {
  const steps = tools.map(({ tool, status, said }) =>
    status === "done" ? (said ?? tool) : `${tool}: ${said ?? status}`,
  );
  const time = seconds === null ? [] : [lasted(seconds)];
  return [...steps, ...time, costWords(format, Number(cost))];
}

// Prices are for a million tokens, and English takes about four for three words
const TOKENS_A_WORD = 4 / 3;

/** "Cedar Large · about $5.30 read, $27 written, per million words". */
export function modelWords(format: Formatter, model: Model): string {
  const price = (tokens: number) => {
    const words = tokens * TOKENS_A_WORD;
    return format.amount(words >= 10 ? Math.round(words) : Math.round(words * 10) / 10, "USD");
  };
  const read = price(model.read_per_million);
  return `${model.name} · about ${read} read, ${price(model.written_per_million)} written, per million words`;
}

const at = (format: Formatter, planned: string) =>
  planned.length === 10 ? format.day(`${planned}T12:00:00`) : format.when(planned);

/** What became of a task: "Thu 11:00 to Thu 14:00". */
export function changeWords(format: Formatter, { kind, was, now }: Changed): string {
  if (was !== now) {
    if (was && now) return `${at(format, was)} to ${at(format, now)}`;
    if (now) return at(format, now);
    if (was) return `Was ${at(format, was)}, not planned now`;
  }
  return kind === "added" ? "Added" : "Changed";
}

type Approval = Schemas["DecisionView"];

/** What you answered to an approval; null while it waits. */
export function answerWords(format: Formatter, card: Approval): string | null {
  if (card.state === "open") return null;
  const title = card.payload.title;
  if (card.state === "dismissed") return `No longer needed: ${title}`;
  if (card.state === "expired") return `Nobody answered, so it is a no: ${title}`;
  const yes = card.answer?.template === "approve" && card.answer.approved;
  const time = card.answered_at ? `, ${format.when(card.answered_at)}` : "";
  return `You said ${yes ? "yes" : "no"}: ${title}${time}`;
}

/** What the chat makes, beside it: the name of the panel. null: nothing yet. */
export function makes({ approvals, changed, items }: Chat): string | null {
  if (approvals.some((card) => card.state === "open")) return "For your yes";
  if (changed.length) return "The changes";
  return items.length ? "About" : null;
}
