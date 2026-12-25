// Writing in a chat, or in one it starts: what is typed, what is on its way, and what Jess held back as it may be a key.

import { useState } from "react";

import { type HeldBack, type Place, samePlace, useChats } from "@/shell/chats-context";
import { useSay } from "@/shell/undo-context";

/** `onStarted`: the first message started this chat. */
export function useTalk(place: Place, onStarted?: (chatId: string) => void) {
  const { say, held: all, release } = useChats();
  const line = useSay();
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const held = all.find((each) => samePlace(each.place, place));
  const tell = async (to: Place, text: string, sendAnyway: boolean) => {
    setDraft("");
    setSending(text);
    const said = await say(to, text, sendAnyway);
    setSending(null);
    if ("refused" in said) {
      line(said.refused);
      // What you wrote since stays, and what is held back stays on its card
      if (!sendAnyway) setDraft((typed) => typed || text);
    } else if ("chatId" in said && to.chatId === null) onStarted?.(said.chatId);
    return said;
  };
  return {
    draft,
    setDraft,
    sending,
    held,
    send: (text: string) => void tell(place, text, false),
    sendAnyway: async (it: HeldBack) => {
      const said = await tell(it.place, it.text, true);
      if (!("refused" in said)) release(it);
    },
    edit: (it: HeldBack) => {
      release(it);
      setDraft(it.text);
    },
  };
}

export type Talk = ReturnType<typeof useTalk>;
