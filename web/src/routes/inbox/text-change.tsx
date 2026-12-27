// "Change it" on a text Jess wrote, a draft or a message (daily-1-mail.js): it is written again on the same card, in
// its place, and nothing is sent by it. What you asked stays said until the card has its new text, also when the card
// is drawn anew with it.

import { skipToken, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { Warning } from "@/components/surfaces";
import { ChangeForm } from "@/routes/inbox/change-form";
import type { Card } from "@/routes/inbox/data";
import { draftOf } from "@/routes/inbox/mail-data";

interface Asked {
  /** The card's version then: a later one has the new text. */
  version: number;
  /** The chat your words are in. */
  chatId: string;
}

function refusal(error: unknown): string {
  if (error instanceof TypeError) return "You're offline. Say it again when you're back.";
  if (error instanceof ApiError) {
    if (error.status === 404) return "This isn't here any more. It was sent or deleted meanwhile.";
    if (error.code === "key_in_answer")
      return "That looks like a key, and I never read keys. Say it without the key.";
    if (error.code === "updating") return "I'm updating. Say it again in a while.";
  }
  return "I couldn't take that. Try again.";
}

function ask(card: Card, change: string) {
  const draft = draftOf(card);
  return send((init) =>
    draft
      ? api.POST("/api/mail/drafts/{draft_id}/change", {
          params: { path: { draft_id: draft } },
          body: { change },
          ...init,
        })
      : api.POST("/api/mail/messages/{decision_id}/change", {
          params: { path: { decision_id: card.id } },
          body: { change },
          ...init,
        }),
  );
}

function useTextChange(card: Card) {
  const client = useQueryClient();
  const queryKey = ["text-change", card.id];
  // Only ever written here: the card is drawn anew with its new text, and this outlives it
  const { data: asked } = useQuery<Asked>({ queryKey, queryFn: skipToken, gcTime: Infinity });
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const say = async (change: string) => {
    setBusy(true);
    setRefused(null);
    try {
      const { chat_id } = await ask(card, change);
      client.setQueryData<Asked>(queryKey, { version: card.version, chatId: chat_id });
      setOpen(false);
    } catch (error) {
      setRefused(refusal(error));
    }
    setBusy(false);
  };
  return { asked, open, setOpen, busy, refused, say };
}

/** Above the card: it is being changed, or it was. */
function Changing({ card, asked }: { card: Card; asked: Asked }) {
  const changed = card.version > asked.version;
  return (
    <p className="small muted">
      {changed ? (
        draftOf(card) ? (
          "I changed it, here and in Gmail."
        ) : (
          "Changed."
        )
      ) : (
        <>
          I&apos;m changing it. The new text comes here in a moment.{" "}
          <Link className="link" to="/chats" search={{ open: asked.chatId }}>
            Open the chat
          </Link>
        </>
      )}
    </p>
  );
}

/** A card whose text can be changed: `children` draws it, given what opens the form under it. */
export function Changeable({
  card,
  children,
}: {
  card: Card;
  children: (onChange: () => void) => ReactNode;
}) {
  const { asked, open, setOpen, busy, refused, say } = useTextChange(card);
  return (
    <div className="grid gap-4">
      <div role="status" className="empty:hidden">
        {asked && <Changing card={card} asked={asked} />}
      </div>
      {children(() => {
        setOpen(true);
      })}
      {open && refused && <Warning>{refused}</Warning>}
      {open && (
        <ChangeForm
          hint="The new text comes here. Nothing is sent by this."
          busy={busy}
          onSay={(change) => void say(change)}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}
