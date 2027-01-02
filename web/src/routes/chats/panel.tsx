// What a chat makes, beside it (daily-4-chats.js): what waits for your yes, what I found to connect, what its work makes, the tasks it changed, and the tasks and
// projects it is about, or the one you do together. On a phone, the other side of the chat.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import type { Schemas } from "@/api/client";
import { Markdown } from "@/components/markdown";
import { written } from "@/lib/markers";
import { KINDS } from "@/routes/brain/words";
import { itemQuery } from "@/routes/projects/data";
import { KIND_WORD } from "@/routes/projects/page/more";
import { dueDay } from "@/routes/projects/words";
import { useAnswers } from "@/shell/answers-context";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import { spacesQuery } from "@/shell/queries";
import { ChatCard } from "./chat-card";
import { AboutFound } from "./connect-card";
import type { Chat } from "./data";
import { InYourInbox } from "./inbox-cards";
import { TogetherButtons } from "./together";
import { changeWords, forYourYes, inHand, timeOf, toConnect } from "./words";

// The first ones: a chat that went over a whole project is about more than a panel shows
const MOST_ITEMS = 5;

function Facts({ facts }: { facts: [string, string][] }) {
  return (
    <dl className="facts">
      {facts.map(([name, value], i) => (
        <div key={i} className="contents">
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

interface AboutProps {
  item: Schemas["ItemRef"];
  /** This chat was opened for it, at its time. */
  together: Chat["together"];
}

function About({ item, together }: AboutProps) {
  const format = useFormat();
  const now = useNow();
  const { data } = useQuery(itemQuery(item.id));
  const { data: spaces = [] } = useQuery(spacesQuery);
  const space = spaces.find(({ id }) => id === data?.space_id)?.name;
  const facts: [string, string | undefined][] = [
    ["Who", together && data?.owner === "together" ? "Together" : undefined],
    ["When", together ? timeOf(format, now, together) : undefined],
    ["Project", data?.parent?.title],
    ["Space", space],
    ["Due", data?.due ? dueDay(format, data.due) : undefined],
  ];
  return (
    <section className="sec">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3>{data ? KIND_WORD[data.preset] : "Task"}</h3>
        <Link className="link small" to="/projects/$itemId" params={{ itemId: item.id }}>
          Open it
        </Link>
      </div>
      <p>{item.title}</p>
      <Facts facts={facts.filter((fact): fact is [string, string] => fact[1] !== undefined)} />
      {together && <TogetherButtons together={together} />}
    </section>
  );
}

export function Panel({ chat, back }: { chat: Chat; back: string }) {
  const format = useFormat();
  const { cards, changed, made, page } = chat;
  // Gone through card by card, it is about the task of the one in hand
  const items = cards.length
    ? chat.items.filter(({ id }) => id === inHand(chat)?.item_id)
    : chat.items;
  const { refused } = useAnswers();
  return (
    <>
      {forYourYes(chat, refused).map((card) => (
        <ChatCard key={card.id} card={card} back={back} />
      ))}
      {toConnect(chat).map((view) => (
        <AboutFound key={view.id} view={view} />
      ))}
      <InYourInbox chat={chat} />
      {made && (
        <section className="sec">
          {made.so_far ? <h3>So far</h3> : chat.together && <h3>{made.name}</h3>}
          <Markdown className="made" text={written(format, made.text)} />
        </section>
      )}
      {changed.length > 0 && (
        <section className="sec">
          <h3>Changed tasks</h3>
          <Facts facts={changed.map((task) => [task.title, changeWords(format, task)])} />
        </section>
      )}
      {page && (
        <section className="sec">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3>{KINDS[page.kind]}</h3>
            <Link className="link small" to="/brain" search={{ open: page.path }}>
              Open it
            </Link>
          </div>
          <p>{page.name}</p>
        </section>
      )}
      {items.slice(0, MOST_ITEMS).map((item) => (
        <About
          key={item.id}
          item={item}
          together={chat.together?.item_id === item.id ? chat.together : null}
        />
      ))}
    </>
  );
}
