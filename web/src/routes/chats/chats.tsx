// Chats (features §9b, daily-4-chats.js): the list, the chat open beside it, and what it makes. On a phone the open one
// takes the place of the list.

import { useNavigate } from "@tanstack/react-router";

import { useShortcut } from "@/shell/shortcut-registry";
import { Conversation, NewChat } from "./conversation";
import type { Listed } from "./data";
import { ChatList } from "./list";
import { useChatList } from "./use-chat-list";

/** The address of a chat not started yet. */
export const NEW = "new";

type Open = (id: string | null, replace?: boolean) => void;

/** `j` and `k` open the next and the previous chat, and take the focus to their rows. */
function useMoving(chats: Listed[], open: string | undefined, onOpen: Open) {
  const move = (step: number) => {
    const next = chats[chats.findIndex(({ id }) => id === open) + step];
    if (!next) return;
    onOpen(next.id, true);
    const row = document.querySelector<HTMLElement>(`[data-chat="${next.id}"]`);
    row?.focus();
    row?.scrollIntoView({ block: "nearest" });
  };
  useShortcut("next", () => {
    move(1);
  });
  useShortcut("previous", () => {
    move(-1);
  });
}

export function ChatsScreen({
  open,
  page,
}: {
  open?: string | undefined;
  page?: string | undefined;
}) {
  const navigate = useNavigate();
  const list = useChatList();
  const onOpen: Open = (id, replace = false) =>
    void navigate({ to: "/chats", search: id ? { open: id } : {}, replace });
  const onBack = () => {
    onOpen(null);
  };
  useMoving(list.chats, open, onOpen);
  return (
    <div className="chats" data-open={open ? "chat" : "list"}>
      <div className="chats-side">
        <ChatList
          list={list}
          open={open}
          onOpen={onOpen}
          onNew={() => {
            onOpen(NEW);
          }}
        />
      </div>
      {open && open !== NEW ? (
        <Conversation key={open} id={open} onBack={onBack} />
      ) : (
        <NewChat
          key={page}
          page={page}
          onBack={onBack}
          onStarted={(id) => {
            onOpen(id, true);
          }}
        />
      )}
    </div>
  );
}
