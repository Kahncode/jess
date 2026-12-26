// "Help me with this", on every setup guide (features §18c, jess-1-guide.js): a chat beside the guide that knows it,
// the step you are at and what its last test found. Only once a model is set: the written steps stand on their own.

import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";

import { api, send } from "@/api/client";
import { LinkButton } from "@/components/button";
import { SetupGuide, type SetupGuideProps } from "@/components/guide";
import type { Guide } from "@/guides/guide";
import { choicesQuery } from "@/routes/models/data";
import type { GuideContext } from "@/shell/chats-context";
import { dropped, useAttaching } from "./attaching";
import { Composer } from "./composer";
import { type Chat, chatQuery, usualModel } from "./data";
import { type Found, foundBy, type TestResults } from "./guide-found";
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
  const before = useKeepTold(chatId, context);
  const talk = useTalk({ chatId, guide: context }, { onStarted: setChatId, before });
  const attaching = useAttaching(talk);
  return (
    <section
      className="guide-chat"
      aria-label="Help with this"
      onDragOver={(event) => {
        event.preventDefault();
      }}
      onDrop={dropped(attaching)}
    >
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
        onSend={talk.send}
        attaching={attaching}
      />
      <p className="small muted">
        Keys go in the guide&apos;s own fields, never here. Hide any key before you send a picture.
      </p>
    </section>
  );
}

interface HelpBesideProps {
  guide: Guide;
  /** The step you are at, from 1. */
  step: number;
  /** What its last test found, or what stopped it, in words. */
  lastTest: string | null;
  /** Nothing is wrong: help already open stays, and none is offered. */
  works?: boolean;
  children: ReactNode;
}

/** A guide, or what its test found, with its help beside it. Never inside a form: the help has its own. */
export function HelpBeside({ guide, step, lastTest, works, children }: HelpBesideProps) {
  const { data: choices } = useQuery(choicesQuery);
  const [open, setOpen] = useState(false);
  const context: GuideContext = {
    id: guide.id,
    name: guide.name,
    steps: guide.steps.map(({ title }) => title),
    step: Math.min(step, guide.steps.length),
    last_test: lastTest,
  };
  return (
    <div className="guide-help" data-open={open ? "" : undefined}>
      <div className="guide-steps">
        {children}
        {usualModel(choices) !== null && !open && !works && (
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

type HelpedGuideProps<F extends string> = SetupGuideProps<F> & {
  /** What its last test found. */
  results?: TestResults | null | undefined;
  /** What stopped it before its test, when it ends elsewhere, such as in a sign-in. */
  stopped?: Found | null;
};

/** A setup guide with its help. */
export function HelpedGuide<F extends string>({ results, stopped, ...props }: HelpedGuideProps<F>) {
  const guide = props.guide as unknown as Guide;
  const found = stopped ?? foundBy(guide, results);
  const latest = stopped?.words ?? results ?? null;
  const [at, setAt] = useState<{ step: number; latest: unknown }>({ step: 1, latest: null });
  // A test moves you to the step that fixes it, until you go to another
  const step = found.step !== null && at.latest !== latest ? found.step : at.step;
  return (
    <HelpBeside guide={guide} step={step} lastTest={found.words}>
      <SetupGuide
        {...props}
        onStep={(n) => {
          setAt({ step: n, latest });
        }}
      />
    </HelpBeside>
  );
}
