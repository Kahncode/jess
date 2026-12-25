// The list of chats (daily-4-chats.js): the last written in first, today's, then the earlier ones, each with its state
// and its last line.

import { Button } from "@/components/button";
import { Dot } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import type { Listed } from "./data";
import type { useChatList } from "./use-chat-list";
import { gistOf, STATES } from "./words";

function Row({ chat, on, onOpen }: { chat: Listed; on: boolean; onOpen: () => void }) {
  const format = useFormat();
  const now = useNow();
  const state = chat.state && STATES[chat.state];
  const day = format.day(chat.updated_at, now);
  return (
    <button
      type="button"
      className="chat-row"
      data-chat={chat.id}
      aria-current={on ? "true" : undefined}
      onClick={onOpen}
    >
      {state ? <Dot status={state.dot} /> : <span />}
      <span className="text">
        <b>{chat.title}</b>
        {state && <span className="small">{state.word}</span>}
        <span className="small muted">{gistOf(format, chat)}</span>
      </span>
      <span className="small muted num">
        {day === "Today" ? format.time(chat.updated_at) : day}
      </span>
    </button>
  );
}

export function ChatList({
  list: { query, chats },
  open,
  onOpen,
  onNew,
}: {
  list: ReturnType<typeof useChatList>;
  open: string | undefined;
  onOpen: (id: string) => void;
  onNew: () => void;
}) {
  const format = useFormat();
  const today = format.dayKey(useNow());
  const isToday = (chat: Listed) => format.dayKey(chat.updated_at) === today;
  const rows = (shown: Listed[]) =>
    shown.map((chat) => (
      <Row
        key={chat.id}
        chat={chat}
        on={chat.id === open}
        onOpen={() => {
          onOpen(chat.id);
        }}
      />
    ));
  const [now, earlier] = [chats.filter(isToday), chats.filter((chat) => !isToday(chat))];
  return (
    <>
      <div className="flex items-center gap-2 px-2">
        <h1 className="grow">Chats</h1>
        <Button action="add" small onClick={onNew}>
          New chat
        </Button>
      </div>
      {now.length > 0 && <div>{rows(now)}</div>}
      {earlier.length > 0 && (
        <div>
          <div className="label px-2">Earlier</div>
          {rows(earlier)}
        </div>
      )}
      {query.isError && <p className="muted px-2">I couldn&apos;t read your chats.</p>}
      {query.data && !chats.length && <p className="muted px-2">No chats yet.</p>}
      {query.hasNextPage && (
        <div className="px-2">
          <Button action="show" small onClick={() => void query.fetchNextPage()}>
            Show older
          </Button>
        </div>
      )}
    </>
  );
}
