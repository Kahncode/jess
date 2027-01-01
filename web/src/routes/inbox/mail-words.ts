// What the mail cards say in a list, and what came of an email, in words (daily-1-mail.js, jess-automations.js).

import type { IconName } from "@/components/actions";
import type { Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { type Card, isFound } from "@/routes/inbox/data";
import { draftOf, isHandOff, isMailDraft, isWriteReply } from "@/routes/inbox/mail-data";
import { modelTitle } from "@/routes/inbox/model-words";
import { partTitle } from "@/routes/imports/words";
import { besideOf, spokenDay } from "@/routes/inbox/time-words";
import { count } from "@/shell/adding/words";

/** One of an approval's facts, as code wrote it. */
export function factOf({ payload }: Card, label: string): string | undefined {
  if (payload.template !== "approve") return undefined;
  return payload.facts.find((fact) => fact.label === label)?.value;
}

/** A card's title in a list, or once it is closed. */
export function titleOf(card: Card): string {
  const whom = isWriteReply(card) && factOf(card, "To");
  if (whom) return `Write a reply to ${whom}?`;
  const found = isFound(card) ? besideOf(card, "capture") : undefined;
  // In a list it is what was found: the question is on the card
  if (found?.source) return `${count(found.said.length, "thing")} from "${found.source}"`;
  const part = besideOf(card, "import_part");
  if (part) return partTitle(part);
  return modelTitle(card) ?? card.payload.title;
}

/** The line under a mail card's title in a list. */
export function mailGist(card: Card): string | undefined {
  const day = besideOf(card, "mail_day");
  if (day) {
    const need = day.needs_you.length;
    return `${String(need)} ${need === 1 ? "needs" : "need"} you, ${String(day.rest.length)} ${day.rest.length === 1 ? "needs" : "need"} nothing`;
  }
  const thread = besideOf(card, "thread");
  if (thread) return `${count(thread.emails, "email")} about several things`;
  const added = isFound(card) ? besideOf(card, "capture") : undefined;
  if (added?.source && added.projects) return `For ${String(added.projects)} of your projects`;
  const strangers = besideOf(card, "injections");
  if (strangers)
    return `${strangers.found.length === 1 ? "It seems" : "They seem"} to give me orders`;
  if (isMailDraft(card)) return "The draft is in Gmail";
  if (isHandOff(card))
    return besideOf(card, "message")?.message.link
      ? "Ready to send from WhatsApp"
      : "Ready for you to send";
  if (isWriteReply(card) || draftOf(card)) return factOf(card, "Subject");
  return undefined;
}

/** Over what was found: "14 emails, 02/12 to today. Nothing is added until you say so."; of a file, only the second. */
export function foundNote(format: Formatter, read: Schemas["ThreadRead"] | null | undefined) {
  const until = "Nothing is added until you say so.";
  if (!read) return until;
  const day = (at: string) => spokenDay(format, at, (other) => format.monthDay(other));
  const days = [...new Set([read.first_at, read.last_at].map(day))].join(" to ");
  return `${count(read.emails, "email")}, ${days}. ${until}`;
}

export function mailIcon(card: Card): IconName | undefined {
  if (besideOf(card, "injections")) return "warn";
  if (besideOf(card, "thread")) return "mail";
  const added = besideOf(card, "capture");
  if (added?.source) return added.thread ? "mail" : "file";
  if (isHandOff(card)) return "chat";
  if (besideOf(card, "mail_day") || isMailDraft(card) || isWriteReply(card) || draftOf(card))
    return "mail";
  return undefined;
}

/** Who an email is from: the name, else the address. Someone else's words. */
export const whoOf = (email: { sender: string | null; sender_name: string }): string =>
  [email.sender_name, email.sender].find(Boolean) ?? "No sender";

const MATTERS = "It matters";
const NOT = "It doesn't matter";

/** The button that says the other thing of an email. */
export const otherWord = (matters: boolean) => (matters ? NOT : MATTERS);
/** What you said of it. */
export const saidWord = (matters: boolean) =>
  matters ? "You said it matters" : "You said it doesn't matter";

const CALLS: Record<string, string> = {
  reply: "Expects a reply",
  task: "Something to do",
  meeting: "A meeting",
  arrived: "Something came",
};

/** What Jess found in it: "Expects a reply, something to do"; "Nothing" when it calls for nothing. */
export function callsWords(calls: readonly string[], matters: boolean): string {
  const said = calls.flatMap((call) => CALLS[call] ?? []);
  if (!said.length) return matters ? "For you to see" : "Nothing";
  return said
    .map((words, i) => (i ? words.charAt(0).toLowerCase() + words.slice(1) : words))
    .join(", ");
}

type Sorted = Schemas["SortedEmailView"];

const REPLY = { ready: "A reply is ready", sent: "Answered" } as const;

/** What came of an email that was sorted. */
export function outcomeWords(email: Sorted, matters: boolean): string {
  if (email.outcome === "held_back") return "It seems to give me orders, so I took nothing from it";
  if (email.outcome === "unreadable") return "I couldn't make sense of it";
  if (email.outcome === "gone") return "Gone from your mailbox before I read it";
  if (email.reply) return REPLY[email.reply];
  return callsWords(email.calls_for, matters);
}
