// Saying something to Jess from anywhere (features §9b, §18b): the Jess bar, a chat and a guide's help send through
// here, so a key is caught the same way in each.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useMemo, useRef, useState } from "react";

import { api, ApiError, type Schemas, send } from "@/api/client";
import { base64Of, pictureType } from "@/lib/pictures";
import {
  type CaughtKey,
  ChatsContext,
  type HeldBack,
  type Place,
  type Said,
  samePlace,
} from "@/shell/chats-context";

const REFUSED: Record<string, string> = {
  updating: "I'm updating, so I can't answer until I'm back.",
  not_found: "This chat was deleted.",
  no_vision:
    "The model of this chat can't see pictures. Pick another for conversations in Settings, Tools and models.",
  too_large: "This picture is over 5 MB. Send a smaller one.",
  wrong_type: "I can't read this picture. Send a JPEG, PNG, WebP or GIF.",
};
const FAILED = "I couldn't get this. Try again.";

const toSend = (pictures: readonly File[]) =>
  Promise.all(
    pictures.map(async (file) => ({
      media_type: pictureType(file) ?? file.type,
      content: await base64Of(file),
    })),
  );

async function post(
  { chatId, itemIds = [], guide }: Place,
  text: string,
  sendAnyway: boolean,
  key: string | undefined,
  pictures: readonly File[],
) {
  const said = { text, send_anyway: sendAnyway, pictures: await toSend(pictures) };
  return send(
    (init) =>
      chatId === null
        ? api.POST("/api/chats", {
            body: { ...said, item_ids: itemIds, ...(guide && { guide }) },
            ...init,
          })
        : api.POST("/api/chats/{chat_id}/messages", {
            params: { path: { chat_id: chatId } },
            body: said,
            ...init,
          }),
    key,
  );
}

/** The keys Jess took out, from the text as it was sent: it counts characters as Python does. */
function keysIn(text: string, sent: Schemas["Sent"]): CaughtKey[] {
  const characters = Array.from(text);
  return sent.keys.map(({ name, start, end }) => ({
    id: `${sent.message_id ?? ""}:${String(start)}`,
    chatId: sent.chat_id,
    name,
    value: characters.slice(start, end).join(""),
  }));
}

/** The items on screen, the newest last. */
function useOnScreen() {
  const items = useRef<{ id: string }[]>([]);
  const show = useCallback((id: string) => {
    const shown = { id };
    items.current.push(shown);
    return () => {
      items.current = items.current.filter((each) => each !== shown);
    };
  }, []);
  const onScreen = useCallback(() => items.current.at(-1)?.id ?? null, []);
  return { show, onScreen };
}

export function ChatsProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [held, setHeld] = useState<readonly HeldBack[]>([]);
  const [caught, setCaught] = useState<readonly CaughtKey[]>([]);
  const { show, onScreen } = useOnScreen();

  const say = useCallback(
    async (
      place: Place,
      typed: string,
      sendAnyway = false,
      key?: string,
      pictures: readonly File[] = [],
    ): Promise<Said> => {
      const text = typed.trim();
      try {
        const sent = await post(place, text, sendAnyway, key, pictures);
        const keys = keysIn(text, sent);
        if (keys.length) setCaught((was) => [...was, ...keys]);
        await queryClient.invalidateQueries({ queryKey: ["chat", sent.chat_id] });
        void queryClient.invalidateQueries({ queryKey: ["chats"] });
        return { chatId: sent.chat_id };
      } catch (error) {
        const code = error instanceof ApiError ? error.code : null;
        if (code !== "might_be_a_key") return { refused: REFUSED[code ?? ""] ?? FAILED };
        // One at a time in each chat
        setHeld((was) => [
          ...was.filter((each) => !samePlace(each.place, place)),
          { place, text, pictures },
        ]);
        return { held: true };
      }
    },
    [queryClient],
  );
  const release = useCallback((gone: HeldBack) => {
    setHeld((was) => was.filter((each) => each !== gone));
  }, []);
  const forgetKey = useCallback((id: string) => {
    setCaught((was) => was.filter((each) => each.id !== id));
  }, []);

  const value = useMemo(
    () => ({ say, held, release, caught, forgetKey, show, onScreen }),
    [say, held, release, caught, forgetKey, show, onScreen],
  );
  return <ChatsContext value={value}>{children}</ChatsContext>;
}
