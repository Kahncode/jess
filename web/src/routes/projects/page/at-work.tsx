// Another agent of yours at work on an item (features §18b), as it said, until the time it gave: who, until when, and
// where to see it.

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
