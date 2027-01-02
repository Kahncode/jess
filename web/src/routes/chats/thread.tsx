// What was said in a chat (daily-4-chats.js): your messages, or an agent's, Jess's replies with what each took and its Undo, the reply
// being written, and the cards that wait. The same in Chats and beside a setup guide.

import { Link } from "@tanstack/react-router";
import { Fragment, type ReactNode, useEffect, useRef } from "react";

import { Message as Bubble, ShowWork } from "@/components/chat";
import { Icon } from "@/components/icon";
import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { written } from "@/lib/markers";
import type { Import } from "@/routes/imports/data";
import { AddedImport } from "@/routes/imports/in-chat";
import { type InterviewChat, questionOf } from "@/routes/writing/interview-chat";
import { useChats } from "@/shell/chats-context";
import { useFormat } from "@/shell/format";
import { Listen } from "@/shell/listen";
import { useNow } from "@/shell/now";
import { useUndo } from "@/shell/undo-context";
import { CapCard } from "./cap-card";
import { ChatCard } from "./chat-card";
import { ConnectCard, Connected } from "./connect-card";
import { type Chat, type Message, sortOut } from "./data";
import { HandedWork } from "./handed-work";
import { CardInHand, ClosedCard } from "./inbox-cards";
import { CaughtCard } from "./key-cards";
import { OpenedView } from "./opened";
import { Sources } from "./sources";
import { SentPictures } from "./attached";
import type { Reply } from "./use-reply";
import {
  answerWords,
  doing,
  endedWords,
  inBackground,
  inHand,
  preparedWords,
  ranIn,
  toConnect,
  workSteps,
} from "./words";

const REMOVED = "[key removed]";

/** Yours, as you typed it, or an agent's under its name (`by`), a key taken out marked as such. */
export function Yours({
  text,
  by,
  children,
}: {
  text: string;
  by?: string | undefined;
  children?: ReactNode;
}) {
  return (
    <Bubble from={by === undefined ? "you" : "agent"}>
      {by !== undefined && <p className="small muted">{by}</p>}
      {children}
      <span className="said">
        {text.split(REMOVED).map((part, i) => (
          <Fragment key={i}>
            {i > 0 && <span className="muted">{REMOVED}</span>}
            {part}
          </Fragment>
        ))}
      </span>
    </Bubble>
  );
}

function Replied({ message, last }: { message: Message; last: boolean }) {
  const format = useFormat();
  const undo = useUndo();
  const now = useNow();
  const { text, work } = message;
  const ended = endedWords(message);
  const background = inBackground(work) ?? preparedWords(format, work, now);
  const changeSet = work?.change_set_id;
  return (
    <>
      <Bubble from="jess">
        {background && <p className="small muted">{background}</p>}
        {text && <Markdown className="read" text={written(format, text)} />}
        {ended && (
          <p className="small muted flex items-center gap-2">
            <Icon name={message.ended === "stopped" ? "close" : "warn"} />
            {ended}
          </p>
        )}
        {work && work.tools.length > 0 && (
          <ShowWork steps={workSteps(format, work)} ran={ranIn(work)} />
        )}
        <OpenedView work={work} />
        <Sources pages={message.pages} />
        {text && <Listen id={message.id} text={text} what="this reply" />}
        {changeSet && (
          <button type="button" className="quiet small" onClick={() => void undo(changeSet)}>
            <Icon name="undo" />
            Undo
          </button>
        )}
      </Bubble>
      {last && message.over_limit && <CapCard over={message.over_limit} />}
    </>
  );
}

/** The reply as it is written, then what Jess is at, unless it waits for you. */
function Replying({ reply, asks }: { reply: Reply; asks: boolean }) {
  const format = useFormat();
  if (asks && !reply.text) return null;
  return (
    <Bubble from="jess">
      {reply.text && <Markdown className="read" text={written(format, reply.text)} />}
      {!asks && <Working words={doing(reply.tool)} />}
    </Bubble>
  );
}

interface Line {
  at: string;
  key: string;
  shown: ReactNode;
}

/** The Inbox's cards it went through, each when it was closed: right after the one before, when Jess doesn't say. */
function closedCards({ cards }: Chat): Line[] {
  let at = cards[0]?.created_at ?? "";
  return cards
    .filter(({ state }) => state !== "open")
    .map((card, i) => {
      at = card.answered_at ?? at;
      return { at, key: card.id, shown: <ClosedCard card={card} first={i === 0} /> };
    });
}

/** The messages, your answers to approvals and what you added, where you gave them. */
function useLines(chat: Chat, opened: boolean, imports: readonly Import[]): Line[] {
  const format = useFormat();
  const said = sortOut(chat).said.slice(opened ? 1 : 0);
  const last = said.findLast(({ author }) => author === "jess");
  const messages = said.map((message) => ({
    at: message.created_at,
    key: message.id,
    shown:
      message.author !== "jess" ? (
        <Yours text={message.text} by={message.author === "agent" ? chat.agent?.name : undefined}>
          <SentPictures chatId={chat.id} pictures={message.pictures} />
        </Yours>
      ) : (
        <Replied message={message} last={message === last} />
      ),
  }));
  const answers = chat.approvals.flatMap((card) => {
    const words = answerWords(format, card);
    if (!words) return [];
    const shown = <p className="small muted">{words}</p>;
    return [{ at: card.answered_at ?? card.expires_at ?? card.created_at, key: card.id, shown }];
  });
  // A stable sort: messages keep Jess's order
  const added = imports.map((it) => ({
    at: it.created_at,
    key: it.id,
    shown: <AddedImport it={it} />,
  }));
  return [...messages, ...answers, ...closedCards(chat), ...added].sort(
    (a, b) => Date.parse(a.at) - Date.parse(b.at),
  );
}

/** Stay at the end as it grows, unless you scrolled up to read. */
function useFollowEnd(grows: unknown) {
  const end = useRef<HTMLDivElement>(null);
  const reading = useRef(false);
  useEffect(() => {
    const scroller = end.current?.closest<HTMLElement>("[data-scroll], .frame-body");
    if (!scroller) return;
    const scrolled = () => {
      reading.current = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 80;
    };
    scroller.addEventListener("scroll", scrolled, { passive: true });
    return () => {
      scroller.removeEventListener("scroll", scrolled);
    };
  }, []);
  useEffect(() => {
    if (!reading.current) end.current?.scrollIntoView({ block: "nearest" });
  }, [grows]);
  return end;
}

/** Over the chat of another agent of yours: whose words are in it, and where to change what it may do. */
function OfAgent({ agent }: { agent: NonNullable<Chat["agent"]> }) {
  if (agent.removed)
    return (
      <p className="small muted">
        {agent.name} wrote here, with a key you removed. What it said never counts as yours.
      </p>
    );
  return (
    <p className="small muted">
      {agent.name} writes here, with its own key. What it says never counts as yours.{" "}
      <Link
        className="link"
        to="/settings/$page"
        params={{ page: "connections" }}
        search={{ open: agent.key_id }}
      >
        What it may do
      </Link>
    </p>
  );
}

export interface ThreadProps {
  chat: Chat;
  reply: Reply | null;
  /** The page an answered card comes back to. */
  back: string;
  /** What is being sent: shown at once. */
  sending: string | null;
  /** It is the interview about how you write. */
  interview?: InterviewChat | null | undefined;
  /** Jess opened it, with its name as if you had said it, so that Jess speaks first: that isn't shown, as you didn't. */
  opened?: boolean | undefined;
  /** What you added to it to bring it over. */
  imports?: readonly Import[] | undefined;
  children?: ReactNode;
}

export function Thread(props: ThreadProps) {
  const { chat, reply, back, sending, interview = null, imports = [], children } = props;
  const opened = props.opened ?? interview !== null;
  const { caught } = useChats();
  const lines = useLines(chat, opened, imports);
  const { question } = chat;
  const at = chat.work.map(({ id, doing, question }) => `${id}${doing ?? ""}${question?.id ?? ""}`);
  const end = useFollowEnd([lines.length, inHand(chat)?.id, reply?.text, sending, ...at].join(":"));
  return (
    <>
      {chat.agent && <OfAgent agent={chat.agent} />}
      {lines.map(({ key, shown }) => (
        <Fragment key={key}>{shown}</Fragment>
      ))}
      {reply && <Replying reply={reply} asks={question !== null} />}
      {question && (
        <ChatCard
          key={question.id}
          card={question}
          back={back}
          foot={
            interview
              ? questionOf(interview)
              : "Also in your Inbox. Or just type: I read that instead."
          }
        />
      )}
      {toConnect(chat).map((view) => (
        <ConnectCard key={view.id} view={view} back={back} />
      ))}
      <Connected chat={chat} />
      <HandedWork chat={chat} back={back} />
      <CardInHand chat={chat} back={back} />
      {caught
        .filter(({ chatId }) => chatId === chat.id)
        .map((key) => (
          <CaughtCard key={key.id} caught={key} />
        ))}
      {sending !== null && <Yours text={sending} />}
      {children}
      <div ref={end} />
    </>
  );
}
