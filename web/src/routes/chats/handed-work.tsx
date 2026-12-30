// The work a chat handed to the background (daily-4-chats.js, "Working"): where each is, live, what it asks, and its
// Stop, unless the field's button is that.

import { Message as Bubble } from "@/components/chat";
import { Icon } from "@/components/icon";
import { Markdown } from "@/components/markdown";
import { Working } from "@/components/progress";
import { plainText } from "@/lib/markdown";
import { written } from "@/lib/markers";
import { useFormat } from "@/shell/format";
import { ChatCard } from "./chat-card";
import type { Chat, Handed } from "./data";
import { stoppedByField, useStopWork } from "./stop-work";

/** Where it is: a line while it works; while it waits for your yes, what it has so far. */
function Where({ work, named }: { work: Handed; named: boolean }) {
  const format = useFormat();
  const said = work.doing === null ? null : written(format, work.doing);
  const title = named ? `${work.title}: ` : "";
  if (work.state === "working")
    return <Working words={`${title}${said === null ? "Working on it" : plainText(said)}`} />;
  return (
    <>
      {named && <p className="small muted">{work.title}</p>}
      {said !== null && <Markdown className="read" text={said} />}
    </>
  );
}

export function HandedWork({ chat, back }: { chat: Chat; back: string }) {
  const stop = useStopWork(chat.id);
  const byField = stoppedByField(chat);
  return chat.work.map((work) => (
    <Bubble key={work.id} from="jess">
      <Where work={work} named={chat.work.length > 1} />
      {work.question && (
        <ChatCard
          key={work.question.id}
          card={work.question}
          back={back}
          foot="Also in your Inbox. The work goes on once you answer."
        />
      )}
      {work !== byField && (
        <button
          type="button"
          className="quiet small"
          aria-label={`Stop ${work.title}`}
          onClick={() => {
            stop(work.id);
          }}
        >
          <Icon name="close" />
          Stop
        </button>
      )}
    </Bubble>
  ));
}
