// A part of your own that is a chat, in its place (features §10): Jess speaks first, and you answer with the composer of
// Chats. Opened again, it goes on where it was.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, send } from "@/api/client";
import { Button } from "@/components/button";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { Composer } from "@/routes/chats/composer";
import { Held } from "@/routes/chats/conversation";
import { type Chat, chatQuery } from "@/routes/chats/data";
import { Thread } from "@/routes/chats/thread";
import { useReply } from "@/routes/chats/use-reply";
import { useTalk } from "@/routes/chats/use-talk";
import type { ShownPart } from "./runs";

function Open({ chat }: { chat: Chat }) {
  const reply = useReply(chat.id, chat.replying);
  const talk = useTalk({ chatId: chat.id });
  return (
    <div className="part-chat">
      <div className="talk-lines">
        <Thread
          chat={chat}
          reply={reply}
          back={location.pathname}
          sending={talk.held ? null : talk.sending}
          opened
        >
          <Held talk={talk} />
        </Thread>
      </div>
      <Composer
        chat={chat}
        label="Your answer"
        draft={talk.draft}
        onDraft={talk.setDraft}
        onSend={talk.send}
      />
    </div>
  );
}

/** Its chat: the first time, Jess starts it. */
function useOpened(runId: string, part: ShownPart) {
  const queryClient = useQueryClient();
  const [chatId, setChatId] = useState(part.chat_id);
  const [failed, setFailed] = useState(false);
  const opening = useRef(false);
  const open = () => {
    if (opening.current) return;
    opening.current = true;
    setFailed(false);
    const params = { path: { run_id: runId, part_id: part.id } };
    send((init) =>
      api.POST("/api/routines/runs/{run_id}/parts/{part_id}/chat", { params, ...init }),
    )
      .then(
        ({ chat_id }) => {
          setChatId(chat_id);
          void queryClient.invalidateQueries({ queryKey: ["chat", chat_id] });
        },
        () => {
          setFailed(true);
        },
      )
      .finally(() => {
        opening.current = false;
      });
  };
  return { chatId, failed, open };
}

/** `asks`: it starts when you say so, not by being on the screen. */
export function PartChat({
  runId,
  part,
  asks,
}: {
  runId: string;
  part: ShownPart;
  asks?: boolean;
}) {
  const { chatId, failed, open } = useOpened(runId, part);
  const { data: chat } = useQuery({ ...chatQuery(chatId ?? ""), enabled: chatId !== null });
  const starts = !asks && chatId === null;
  const start = useRef(open);
  useEffect(() => {
    if (starts) start.current();
  }, [starts]);
  if (chat) return <Open key={chat.id} chat={chat} />;
  if (failed || (asks && chatId === null))
    return (
      <div className="grid gap-3">
        {failed && <Warning>I couldn&apos;t open this part. Try again.</Warning>}
        <div>
          <Button action="run" onClick={open}>
            {failed ? "Try again" : "Start"}
          </Button>
        </div>
      </div>
    );
  return <Working words="Opening it" />;
}
