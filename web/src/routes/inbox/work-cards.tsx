// Beside the cards of the work Jess takes (daily-1-work.js): the task an offer is for and what Jess would do; what its
// work found, the task it is on, and how it got there.

import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import type { Schemas } from "@/api/client";
import { ShowWork } from "@/components/chat";
import { Markdown } from "@/components/markdown";
import type { Formatter } from "@/lib/format";
import { written } from "@/lib/markers";
import { useAssistant } from "@/lib/theme";
import { workSteps } from "@/routes/chats/words";
import { Facts, Part } from "@/routes/inbox/beside";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf } from "@/routes/inbox/time-words";
import { dueDay, ownerWord } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function Task({ task, format }: { task: Schemas["WorkTask"]; format: Formatter }) {
  const { name } = useAssistant();
  const title = task.item_id ? (
    <Link className="link" to="/projects/$itemId" params={{ itemId: task.item_id }}>
      {task.title}
    </Link>
  ) : (
    task.title
  );
  const rows: [string, ReactNode][] = [
    ["Task", title],
    ["Who", ownerWord(task.owner, name)],
    ...(task.due ? [["Due", dueDay(format, task.due)] as [string, string]] : []),
    ["Space", task.space],
  ];
  return (
    <Part title={task.owner === "jess" ? "The task" : "Your task"}>
      <Facts rows={rows} />
    </Part>
  );
}

function Offer({ beside, format }: { beside: BesideOf<"offer">; format: Formatter }) {
  const would: [string, string][] = [
    ["Without you", capital(beside.does)],
    ...(beside.asks_before
      ? [["With your yes", capital(beside.asks_before)] as [string, string]]
      : []),
  ];
  return (
    <>
      <Task task={beside.task} format={format} />
      <Part title="What I would do">
        <Facts rows={would} />
      </Part>
    </>
  );
}

function Work({ beside, format }: { beside: BesideOf<"work">; format: Formatter }) {
  return (
    <>
      {beside.found && (
        <Part title={beside.state === "asks" ? "So far" : "What I found"}>
          <Markdown text={written(format, beside.found)} />
        </Part>
      )}
      <Task task={beside.task} format={format} />
      <ShowWork steps={workSteps(format, beside.took)} />
    </>
  );
}

/** Beside the card open, when it is about work Jess takes. */
export function WorkAside({ card }: { card: Card }) {
  const format = useFormat();
  const offer = besideOf(card, "offer");
  const work = besideOf(card, "work");
  if (!offer && !work) return null;
  return (
    <aside className="inbox-aside">
      {offer && <Offer beside={offer} format={format} />}
      {work && <Work beside={work} format={format} />}
    </aside>
  );
}
