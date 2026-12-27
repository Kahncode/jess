// The Inbox's mail cards (daily-1-mail.js): which each is, the email read beside it, and your word on how one was
// sorted. An email's people, subject and text are someone else's words: only ever text.

import { queryOptions, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { useSay, useWrite } from "@/shell/undo-context";

export type Message = Schemas["MessageShown"];

/** Whether to write the reply someone expects (jess/commands/mail_replies/replies.py): nothing leaves with a yes. */
export function isWriteReply(card: Card): boolean {
  return besideOf(card, "effect")?.action === "mail.write_reply";
}

/** A message Jess can't send, for you to send from its app (jess/commands/mail_replies/hand_off.py). */
export function isHandOff(card: Card): boolean {
  return card.kind === "messages.hand_off" && besideOf(card, "message") !== undefined;
}

/** A draft you send from the mailbox (jess/commands/mail_replies/offering.py). */
export function isMailDraft(card: Card): boolean {
  return card.kind === "mail.draft" && besideOf(card, "message") !== undefined;
}

/** The draft in the mailbox that the card would send, or shows; "Change it" writes it again. */
export function draftOf(card: Card): string | undefined {
  const message = besideOf(card, "effect")?.message ?? besideOf(card, "message")?.message;
  return message?.draft_id ?? undefined;
}

/** Whether what sits beside the card is about mail, or a message (mail-aside.tsx). */
export function hasOwnAside(card: Card): boolean {
  const kinds = ["message", "mail_day", "injections"] as const;
  return (
    isWriteReply(card) ||
    draftOf(card) !== undefined ||
    kinds.some((kind) => besideOf(card, kind) !== undefined)
  );
}

/** An address to open in another tab: only ever a page of the web, never a link that runs something. */
export function pageAt(link: string | null | undefined): string | undefined {
  return link && URL.parse(link)?.protocol === "https:" ? link : undefined;
}

export function openPage(address: string): void {
  window.open(address, "_blank", "noopener,noreferrer");
}

/** One email as it is in the mailbox now. It never changes once there. */
export const emailQuery = (id: string) =>
  queryOptions({
    queryKey: ["email", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/mail/emails/{email_id}", { params: { path: { email_id: id } } })),
    staleTime: Infinity,
    retry: false,
  });

/** Why a change to a sorted email didn't go in. */
function refusal(error: unknown): string {
  if (error instanceof TypeError) return "You're offline, so I didn't note it. Try again later.";
  if (error instanceof ApiError && error.status === 404) return "This email isn't there any more.";
  if (error instanceof ApiError && error.code === "updating")
    return "I'm updating. Try again in a while.";
  return "I couldn't note that. Try again.";
}

/** What an email's correction, or reading it anyway, changes on a screen. */
const READS = ["inbox", "sorted-mail"];

/**
 * Your word on emails: `said` holds it from the press until what Jess keeps is read again, so it shows at once and goes
 * back when it is refused or undone.
 */
export function useSortedWrites() {
  const write = useWrite();
  const say = useSay();
  const client = useQueryClient();
  const [said, setSaid] = useState<Readonly<Record<string, boolean>>>({});
  const forget = (id: string) => {
    setSaid((was) => Object.fromEntries(Object.entries(was).filter(([key]) => key !== id)));
  };
  const send = async (id: string, value: boolean, call: Parameters<typeof write>[0]) => {
    setSaid((was) => ({ ...was, [id]: value }));
    try {
      await write(call);
      await Promise.all(READS.map((key) => client.invalidateQueries({ queryKey: [key] })));
    } catch (error) {
      say(refusal(error));
    }
    forget(id);
  };
  const params = (id: string) => ({ params: { path: { email_id: id } } });
  return {
    said,
    correct: (id: string, matters: boolean) =>
      send(id, matters, (init) =>
        api.PUT("/api/mail/sorted/{email_id}/correction", {
          ...params(id),
          body: { matters },
          ...init,
        }),
      ),
    readAnyway: (id: string) =>
      send(id, true, (init) =>
        api.POST("/api/mail/sorted/{email_id}/read-anyway", { ...params(id), ...init }),
      ),
  };
}

export type SortedWrites = ReturnType<typeof useSortedWrites>;
