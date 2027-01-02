// The words of Chats (voice.md): a chat's state in the list, what Jess is at, how a reply ended, what it took.

import type { Schemas } from "@/api/client";
import type { Status } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { plainText } from "@/lib/markdown";
import { written } from "@/lib/markers";
import { titleOf } from "@/routes/inbox/mail-words";
import type { Answers } from "@/shell/answers-context";
import type { Changed, Chat, Listed, Message, Work } from "./data";

export const STATES: Record<NonNullable<Listed["state"]>, { word: string; dot: Status }> = {
  question: { word: "Needs an answer", dot: "soon" },
  needs_yes: { word: "Needs your yes", dot: "soon" },
  replying: { word: "Replying", dot: "active" },
  working: { word: "Working", dot: "active" },
  reported_back: { word: "Reported back", dot: "done" },
  stopped: { word: "Stopped", dot: "idle" },
  failed: { word: "Couldn't answer", dot: "failed" },
  interrupted: { word: "Cut off", dot: "idle" },
};

/** Where a chat is, in the list: what waits for you or goes on first, then its task's time. null: nothing to say. */
export function stateOf(format: Formatter, { state, together_until: until }: Listed, now: Date) {
  if (state) return STATES[state];
  if (!until || Date.parse(until) <= now.getTime()) return null;
  return { word: `Together, until ${format.time(until)}`, dot: "active" as const };
}

/** "Today 14:00 to 15:00"; undefined: it has no time. */
export const timeOf = (
  format: Formatter,
  now: Date,
  { starts_at, ends_at }: Schemas["TogetherView"],
) =>
  starts_at && ends_at ? `${format.when(starts_at, now)} to ${format.time(ends_at)}` : undefined;

export const gistOf = (format: Formatter, chat: Listed) => plainText(written(format, chat.gist));

const DOING: [RegExp, string][] = [
  [/^plan_replan$/, "Planning your week"],
  [/^(plan|blocks)_/, "Looking at your plan"],
  [/^(calendar|day)/, "Reading your calendar"],
  [/^(settings|rules)_/, "Reading your rules"],
  [/^work_/, "Starting on it"],
  [/^connections_/, "Looking up how it connects"],
  [/^web_(research|search|open)$/, "Reading the web"],
  [/^(code|files|web)_/, "Working it out with code"],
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

function lasted(seconds: number): string {
  const whole = Math.max(1, Math.round(seconds));
  const minutes = Math.round(whole / 60);
  if (whole >= 60) return minutes === 1 ? "1 minute" : `${String(minutes)} minutes`;
  return whole === 1 ? "1 second" : `${String(whole)} seconds`;
}

/** Over what work handed to the background reports; null for a reply of the chat's own. */
export const inBackground = (work: Work | null): string | null =>
  work?.background
    ? `Worked in the background${work.seconds === null ? "" : ` for ${lasted(work.seconds)}`}`
    : null;

/** Over what it prepared before the chat was opened: "Prepared this morning"; null for any other reply. */
export function preparedWords(format: Formatter, work: Work | null, now: Date): string | null {
  if (!work?.prepared_at) return null;
  const day = format.day(work.prepared_at, now);
  if (day !== "Today") return `Prepared ${format.when(work.prepared_at, now)}`;
  return format.clock(work.prepared_at) < 12
    ? "Prepared this morning"
    : `Prepared at ${format.time(work.prepared_at)}`;
}

/** What became of a call that was refused or failed, by its tool and its code. */
const NOT_DONE: Record<string, string> = {
  "web_search no_search": "No search engine answered",
  "web_open address_not_given": "Refused to open a page nobody gave me the address of",
  "web_open address_refused": "Refused to open an address outside the public web",
  "web_open page_unread": "Couldn't read a page",
};

type Took = Pick<Work, "seconds"> & {
  cost: string | number;
  tools: Pick<Work["tools"][number], "tool" | "status" | "said">[];
};

/** Behind Show work: each step, then how long it took and its cost. */
export function workSteps(format: Formatter, { tools, seconds, cost }: Took): string[] {
  const steps = tools.map(({ tool, status, said }) =>
    status === "done"
      ? (said ?? tool)
      : (NOT_DONE[`${tool} ${said ?? ""}`] ?? `${tool}: ${said ?? status}`),
  );
  const time = seconds === null ? [] : [lasted(seconds)];
  return [...steps, ...time, format.dollars(Number(cost))];
}

/** The code it ran, each with what it printed. */
export const ranIn = ({ tools }: Work) =>
  tools.flatMap(({ code, output }, id) => (code === null ? [] : [{ id, code, output }]));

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

type Card = Schemas["DecisionView"];

/** The Inbox card a chat is on now; none: it is about none, or went through them all. */
export const inHand = ({ cards }: Pick<Chat, "cards">): Card | undefined =>
  cards.find(({ state }) => state === "open");

/** What you answered, before the card's title: "You said yes". */
function youSaid({ answer, payload }: Card): string {
  if (answer?.template === "choose" && payload.template === "choose") {
    const chosen = payload.options.find(({ key }) => key === answer.option);
    return `You answered “${chosen?.label ?? answer.option}”`;
  }
  if (answer?.template === "confirm" && payload.template === "confirm")
    return `You answered “${answer.confirmed ? payload.yes_label : payload.no_label}”`;
  if (answer?.template === "fill_in") return `You answered “${answer.value}”`;
  return `You said ${answer?.template === "approve" && answer.approved ? "yes" : "no"}`;
}

/** What you answered to a card, or how it closed; null while it waits. */
export function answerWords(format: Formatter, card: Card): string | null {
  if (card.state === "open") return null;
  const title = titleOf(card);
  if (card.state === "dismissed") return `No longer needed: ${title}`;
  if (card.state === "expired")
    return card.payload.template === "approve" || card.payload.template === "confirm"
      ? `Nobody answered, so it is a no: ${title}`
      : `Nobody answered in time: ${title}`;
  const comma = title.endsWith("?") ? "" : ",";
  const time = card.answered_at ? `${comma} ${format.when(card.answered_at)}` : "";
  return `${youSaid(card)}: ${title}${time}`;
}

type Refused = Answers["refused"];

/** The approvals to show beside a chat: those that wait, and those whose answer came back, until you close them. */
export const forYourYes = ({ approvals }: Pick<Chat, "approvals">, refused: Refused) =>
  approvals.filter(({ id, state }) => state === "open" || refused[id]);

/** What I found to connect, while its card waits for you. */
export const toConnect = ({ connections }: Pick<Chat, "connections">) =>
  connections.filter(({ card, state }) => state === "found" && card?.state === "open");

/** What the chat makes, beside it: the name of the panel. null: nothing yet. */
export function makes(chat: Chat, refused: Refused, brings = false): string | null {
  const { cards, changed, items, made, page } = chat;
  if (forYourYes(chat, refused).length) return "For your yes";
  if (toConnect(chat).length) return "What I found";
  if (brings) return "The parts";
  if (cards.length) return "In your Inbox";
  if (made) return made.name;
  if (changed.length) return "The changes";
  return items.length || page ? "About" : null;
}
