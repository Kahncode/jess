// Writing in a chat, or in one it starts: what is typed, what is on its way, and what Jess held back as it may be a key.

import { useState } from "react";

import { type HeldBack, type Place, samePlace, useChats } from "@/shell/chats-context";
import { useSay } from "@/shell/undo-context";

export interface TalkOptions {
  /** The first message started this chat. */
  onStarted?: (chatId: string) => void;
  /** What Jess must know before it reads the message. The message goes all the same when this fails. */
  before?: () => Promise<void>;
}

export function useTalk(place: Place, { onStarted, before }: TalkOptions = {}) {
  const { say, held: all, release } = useChats();
  const line = useSay();
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  // What an edited message was about: the one sent in its place is too
  const [itemIds, setItemIds] = useState<string[] | undefined>(place.itemIds);
  const held = all.find((each) => samePlace(each.place, place));
  const tell = async (to: Place, text: string, sendAnyway: boolean) => {
    setDraft("");
    setSending(text);
    if (!sendAnyway) await before?.().catch(() => undefined);
    const said = await say(to, text, sendAnyway);
    setSending(null);
    if ("refused" in said) {
      line(said.refused);
      // What you wrote since stays, and what is held back stays on its card
      if (!sendAnyway) setDraft((typed) => typed || text);
    } else {
      setItemIds(place.itemIds);
      if ("chatId" in said && to.chatId === null) onStarted?.(said.chatId);
    }
    return said;
  };
  return {
    draft,
    setDraft,
    sending,
    held,
    /** One at a time: what is typed while another is on its way stays in the field. */
    send: (text: string) => {
      if (sending === null) void tell({ ...place, itemIds }, text, false);
    },
    sendAnyway: async (it: HeldBack) => {
      const said = await tell(it.place, it.text, true);
      if (!("refused" in said)) release(it);
    },
    edit: (it: HeldBack) => {
      release(it);
      setDraft(it.text);
      setItemIds(it.place.itemIds);
    },
  };
}

export type Talk = ReturnType<typeof useTalk>;
