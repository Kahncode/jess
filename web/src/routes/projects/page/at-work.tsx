// Another agent of yours at work on an item (features §18b), as it said, until the time it gave: who, until when, and
// where to see it. And Jess at work on one, or what it waits for.

import type { Schemas } from "@/api/client";
import { OutsideLink } from "@/components/outside-link";
import { timeOrWhen } from "@/routes/inbox/time-words";
import { useFormat } from "@/shell/format";
import { useNow } from "@/shell/now";
import type { Detail } from "../data";

export function AtWork({ item: { agent_at_work: working } }: { item: Detail }) {
  const format = useFormat();
  const now = useNow();
  if (!working || new Date(working.until) <= now) return null;
  return (
    <p className="small muted flex flex-wrap items-center gap-2">
      <span>
        {working.name} is working on it until {timeOrWhen(format, working.until)}
      </span>
      <OutsideLink href={working.link}>See its work</OutsideLink>
    </p>
  );
}

type Held = NonNullable<Schemas["JessAtWork"]["held_by"]>;

const HELD: Record<Held, string> = {
  paused: "I'm paused on this. I start once you resume me.",
  space_paused: "Its space is paused. I start once it is resumed.",
  not_kept: "I start once you keep what it is in.",
  set_aside: "It is set aside. I start once you bring it back.",
  waiting: "I go on once its wait is over.",
  blocked: "I start once what comes before it is done.",
  steps: "I finish it once what is under it is done.",
  agent: "I leave it to the agent that is on it.",
  limit: "I reached a spending limit. I go on once it allows.",
};

export function JessAtWork({ item: { jess_at_work: work } }: { item: Detail }) {
  if (!work) return null;
  const held = work.held_by ? HELD[work.held_by] : "I start on it in a minute.";
  const working = work.doing ? `I'm working on it: ${work.doing}` : "I'm working on it.";
  const says = { working, waiting: "I need your answer. It's in the Inbox.", held };
  return <p className="small muted">{says[work.state]}</p>;
}
