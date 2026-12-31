// A routine one of whose scripts broke (jess-automations.js, "Fixing itself" and "Couldn't fix it"): Jess mends it, with
// nothing to do; once the tries are over, the Inbox's own card, answered here as there.

import { Dot } from "@/components/surfaces";
import { AnswerList } from "@/routes/inbox/answer-list";
import { useInbox } from "@/routes/inbox/data";
import { useFormat } from "@/shell/format";
import { type Automation, idOf, type Repair, troubleOf } from "./data";

/** "at 14:00" today, "yesterday at 14:00" and "on Tue 22/12 at 14:00" before. */
function brokeWhen(format: ReturnType<typeof useFormat>, at: string): string {
  const day = format.day(at);
  const time = `at ${format.time(at)}`;
  if (day === "Today") return time;
  return day === "Yesterday" ? `yesterday ${time}` : `on ${format.shortDay(at)} ${time}`;
}

function Fixing({ repair }: { repair: Repair }) {
  const format = useFormat();
  const does = repair.does.replace(/\.$/, "");
  return (
    <section className="card" role="status">
      <div className="flex items-center gap-2">
        <Dot status="active" />
        <h3>It broke {brokeWhen(format, repair.broke_at)}. I&apos;m fixing it</h3>
      </div>
      <p>
        {does && `It is this part: ${does}. `}I&apos;m changing how I do it, then I run it again.
      </p>
      <p className="small muted">Nothing to do. I tell you if I can&apos;t.</p>
    </section>
  );
}

export function Trouble({ automation }: { automation: Automation }) {
  const { cards } = useInbox();
  const trouble = troubleOf(automation);
  // Always there, so that an answered card steps out in its place
  const asked = cards.filter(({ card }) => card.id === trouble?.decision_id);
  return (
    <>
      {trouble?.state === "mending" && <Fixing repair={trouble} />}
      <AnswerList
        cards={asked}
        back={`/automations?open=${encodeURIComponent(idOf(automation))}`}
      />
    </>
  );
}
