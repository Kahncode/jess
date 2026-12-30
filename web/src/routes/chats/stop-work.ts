// Stopping the work a chat handed to the background: by the field's button, or by its own.

import { useQueryClient } from "@tanstack/react-query";

import { api, send } from "@/api/client";
import { useSay } from "@/shell/undo-context";
import { type Chat, chatQuery } from "./data";

/** Stop a piece of work: the chat then says it was stopped. */
export function useStopWork(chatId: string) {
  const queryClient = useQueryClient();
  const say = useSay();
  return (workId: string) =>
    void send((init) =>
      api.POST("/api/chats/{chat_id}/work/{work_id}/stop", {
        params: { path: { chat_id: chatId, work_id: workId } },
        ...init,
      }),
    )
      .catch(() => {
        say("I couldn't stop. Try again.");
      })
      .then(() => queryClient.invalidateQueries({ queryKey: chatQuery(chatId).queryKey }));
}

/** The one the field's button stops: the only one, while no reply is written. */
export const stoppedByField = ({ work, replying }: Pick<Chat, "work" | "replying">) =>
  replying === null && work.length === 1 ? work[0] : undefined;
