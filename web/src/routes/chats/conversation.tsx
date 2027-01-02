// A chat open (daily-4-chats.js): the conversation, with what it makes beside it, or on its other side on a phone.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { ConfirmDialog } from "@/components/confirm";
import { Icon } from "@/components/icon";
import { Segmented } from "@/components/segmented";
import { useAssistant } from "@/lib/theme";
import { importsQuery, shownBeside } from "@/routes/imports/data";
import { PartsPanel } from "@/routes/imports/parts-panel";
import { SetupGoesOn } from "@/routes/setup/goes-on";
import { INTERVIEW_TITLE, useInterviewOf } from "@/routes/writing/interview-chat";
import { SoFar } from "@/routes/writing/so-far";
import { useAnswers } from "@/shell/answers-context";
import { useSay } from "@/shell/undo-context";
import { Composer } from "./composer";
import { type Chat, chatQuery } from "./data";
import { HeldCard } from "./key-cards";
import { Panel } from "./panel";
import { Thread, Yours } from "./thread";
import { useGoThere } from "./use-go-there";
import { useReply } from "./use-reply";
import { type Talk, useTalk } from "./use-talk";
import { makes } from "./words";

/** "companies/Contoso.md" is Contoso. */
const pageName = (path: string) => (path.split("/").at(-1) ?? path).replace(/\.md$/, "");

function Back({ onBack }: { onBack: () => void }) {
  return (
    <button type="button" className="link back" onClick={onBack}>
      <Icon name="left" />
      Chats
    </button>
  );
}

function DeleteChat({ chat, onGone }: { chat: Chat; onGone: () => void }) {
  const queryClient = useQueryClient();
  const say = useSay();
  const [asking, setAsking] = useState(false);
  const close = () => {
    setAsking(false);
  };
  const remove = async () => {
    close();
    try {
      const params = { path: { chat_id: chat.id } };
      await send((init) => api.DELETE("/api/chats/{chat_id}", { params, ...init }));
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) {
        say("I couldn't delete this chat. Try again.");
        return;
      }
    }
    onGone();
    queryClient.removeQueries({ queryKey: chatQuery(chat.id).queryKey });
    void queryClient.invalidateQueries({ queryKey: ["chats"] });
    say("Chat deleted");
  };
  return (
    <>
      <button
        type="button"
        className="quiet small"
        onClick={() => {
          setAsking(true);
        }}
      >
        <Icon name="trash" />
        Delete chat
      </button>
      <ConfirmDialog
        open={asking}
        title="Delete this chat?"
        text="Its messages go for good. What it changed stays, and so does its cost."
        confirm="Delete it"
        keep="Keep it"
        onConfirm={() => void remove()}
        onClose={close}
      />
    </>
  );
}

export function Held({ talk }: { talk: Talk }) {
  const { held } = talk;
  if (!held) return null;
  return (
    <HeldCard
      held={held}
      onSend={() => void talk.sendAnyway(held)}
      onEdit={() => {
        talk.edit(held);
      }}
    />
  );
}

function Open({ chat, onBack }: { chat: Chat; onBack: () => void }) {
  const [side, setSide] = useState("chat");
  const reply = useReply(chat.id, chat.replying);
  const talk = useTalk({ chatId: chat.id });
  useGoThere(chat);
  const back = `/chats?open=${encodeURIComponent(chat.id)}`;
  const { refused } = useAnswers();
  const interview = useInterviewOf(chat.id);
  const { data: imports = [] } = useQuery(importsQuery(chat.id));
  const parts = shownBeside(imports);
  const made = interview ? INTERVIEW_TITLE : makes(chat, refused, parts.length > 0);
  return (
    <div className="chat" data-side={made ? side : "chat"} data-panel={made ? "" : undefined}>
      <div className="talk">
        <div className="talk-scroll" data-scroll>
          <div className="talk-read">
            <Back onBack={onBack} />
            <SetupGoesOn />
            <div className="talk-head">
              <h2>{chat.title}</h2>
              <DeleteChat chat={chat} onGone={onBack} />
            </div>
            {made && (
              <div className="talk-sides">
                <Segmented
                  label="Side"
                  segments={[
                    { id: "chat", label: "Chat" },
                    { id: "panel", label: made },
                  ]}
                  value={side}
                  onChange={setSide}
                />
              </div>
            )}
            <div className="talk-lines">
              <Thread
                chat={chat}
                reply={reply}
                back={back}
                sending={talk.held ? null : talk.sending}
                interview={interview}
                imports={imports}
              >
                <Held talk={talk} />
              </Thread>
            </div>
          </div>
        </div>
        <Composer
          chat={chat}
          label="Reply"
          draft={talk.draft}
          onDraft={talk.setDraft}
          onSend={talk.send}
          brings
        />
      </div>
      {made && (
        <aside className="chat-panel" aria-label={made}>
          <PartsPanel imports={parts} />
          <Panel chat={chat} back={back} />
          {interview && <SoFar interview={interview} />}
        </aside>
      )}
    </div>
  );
}

export function Conversation({ id, onBack }: { id: string; onBack: () => void }) {
  const { data, error } = useQuery(chatQuery(id));
  if (error && !data)
    return (
      <div className="talk-read">
        <Back onBack={onBack} />
        <p className="muted">
          {error instanceof ApiError && error.status === 404
            ? "I can't find this chat. It may have been deleted."
            : "I couldn't read this chat."}
        </p>
      </div>
    );
  return data ? <Open chat={data} onBack={onBack} /> : null;
}

/** No chat yet: what you write starts one. */
export function NewChat({
  page,
  onBack,
  onStarted,
}: {
  /** The page of the Brain it is about, by its path. */
  page?: string | undefined;
  onBack: () => void;
  onStarted: (id: string) => void;
}) {
  const { name } = useAssistant();
  const talk = useTalk({ chatId: null, page }, { onStarted });
  const said = talk.held ?? talk.sending;
  return (
    <div className="chat" data-side="chat">
      <div className="talk">
        <div className="talk-scroll" data-scroll>
          <div className="talk-read">
            <Back onBack={onBack} />
            {talk.sending !== null && !talk.held && <Yours text={talk.sending} />}
            <Held talk={talk} />
            {!said && (
              <div className="empty">
                <h2>
                  {page ? `What should I know about ${pageName(page)}?` : "What do you need?"}
                </h2>
                <p className="muted">
                  {page
                    ? "I have its page in front of me. Say what is wrong, or what is missing."
                    : "Pick a chat, or start one. A reply carries on when you close it."}
                </p>
              </div>
            )}
          </div>
        </div>
        <Composer
          chat={null}
          label={`Message ${name}`}
          draft={talk.draft}
          onDraft={talk.setDraft}
          onSend={talk.send}
          brings
          onStarted={onStarted}
        />
      </div>
    </div>
  );
}
