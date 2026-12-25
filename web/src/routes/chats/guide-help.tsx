// "Help me with this", on every setup guide (features §18c, jess-1-guide.js): a chat beside the guide that knows it,
// the step you are at and what its last test found. Only once a model is set: the written steps stand on their own.

import { useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";

import { api, send } from "@/api/client";
import { LinkButton } from "@/components/button";
import { SetupGuide, type SetupGuideProps } from "@/components/guide";
import type { Guide } from "@/guides/guide";
import type { GuideContext } from "@/shell/chats-context";
import { Composer } from "./composer";
import { type Chat, chatQuery, choicesQuery, usualModel } from "./data";
import { foundBy, type TestResults } from "./guide-found";
import { Held } from "./conversation";
import { Thread, Yours } from "./thread";
import { useReply } from "./use-reply";
import { useTalk } from "./use-talk";

function Lines({ chat }: { chat: Chat }) {
  const reply = useReply(chat.id, chat.replying);
  return <Thread chat={chat} reply={reply} back={location.pathname} sending={null} />;
}

/** Tell the chat where you are now, when that changed since it was last told. */
function useKeepTold(chatId: string | null, context: GuideContext) {
  const told = useRef(JSON.stringify(context));
  return async () => {
    const now = JSON.stringify(context);
    if (chatId === null || told.current === now) {
      told.current = now;
      return;
    }
    const params = { path: { chat_id: chatId } };
    await send((init) =>
      api.PATCH("/api/chats/{chat_id}", { params, body: { guide: context }, ...init }),
    );
    told.current = now;
  };
}

function HelpChat({ context, onClose }: { context: GuideContext; onClose: () => void }) {
  const [chatId, setChatId] = useState<string | null>(null);
  const { data: chat } = useQuery({ ...chatQuery(chatId ?? ""), enabled: chatId !== null });
  const talk = useTalk({ chatId, guide: context }, setChatId);
  const keepTold = useKeepTold(chatId, context);
  return (
    <section className="guide-chat" aria-label="Help with this">
      <div className="flex items-center gap-2">
        <h3 className="grow">Help with this</h3>
        <LinkButton onClick={onClose}>Close</LinkButton>
      </div>
      {chat && <Lines chat={chat} />}
      {talk.sending !== null && !talk.held && <Yours text={talk.sending} />}
      <Held talk={talk} />
      <Composer
        bare
        chat={chat ?? null}
        label="What do you see?"
        draft={talk.draft}
        onDraft={talk.setDraft}
        onSend={(text) => {
          // It answers all the same when it couldn't be told
          void keepTold()
            .catch(() => undefined)
            .then(() => {
              talk.send(text);
            });
        }}
      />
      <p className="small muted">Keys go in the guide&apos;s own fields, never here.</p>
    </section>
  );
}

/** A setup guide with its help. `results`: what its last test found. */
export function HelpedGuide<F extends string>({
  results,
  ...props
}: SetupGuideProps<F> & { results?: TestResults | null | undefined }) {
  const guide = props.guide as unknown as Guide;
  const { data: choices } = useQuery(choicesQuery);
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState<{ step: number; results: unknown }>({ step: 1, results: null });
  const found = foundBy(guide, results);
  // A test moves you to the step that fixes it, until you go to another
  const step = found.step !== null && at.results !== results ? found.step : at.step;
  const context: GuideContext = {
    id: guide.id,
    name: guide.name,
    steps: guide.steps.map(({ title }) => title),
    step: Math.min(step, guide.steps.length),
    last_test: found.words,
  };
  return (
    <div className="guide-help" data-open={open ? "" : undefined}>
      <div className="guide-steps">
        <SetupGuide
          {...props}
          onStep={(n) => {
            setAt({ step: n, results: results ?? null });
          }}
        />
        {usualModel(choices) !== null && !open && (
          <p className="small">
            Stuck, or does the page look different?{" "}
            <LinkButton
              onClick={() => {
                setOpen(true);
              }}
            >
              Help me with this
            </LinkButton>
          </p>
        )}
      </div>
      {open && (
        <HelpChat
          context={context}
          onClose={() => {
            setOpen(false);
          }}
        />
      )}
    </div>
  );
}
