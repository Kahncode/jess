// What a replan did (features §7, D84; plan-week-1-panes.js, Just replanned): what moved, what you had changed yourself,
// one undo for all of it, and what didn't fit.

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import type { Formatter } from "@/lib/format";
import { capital } from "@/routes/rules/words";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";
import { type PlanResult, type PlanRun, planQuery } from "./data";
import { LeftList } from "./left-out";
import type { Planning } from "./use-plan";
import { endedText, shortWhen, spokenWhen } from "./words";

/** "I moved 3 blocks, added 2 and removed 1." */
function countsText({ moved, added, removed }: PlanResult): string {
  const [first, ...others] = [
    ["moved", moved.length] as const,
    ["added", added.length] as const,
    ["removed", removed.length] as const,
  ].filter(([, count]) => count > 0);
  if (!first) return "Everything stays where it was.";
  const said = [
    `${first[0]} ${String(first[1])} ${first[1] === 1 ? "block" : "blocks"}`,
    ...others.map(([verb, count]) => `${verb} ${String(count)}`),
  ];
  const last = said.pop() ?? "";
  return `I ${said.length ? `${said.join(", ")} and ${last}` : last}.`;
}

/** What you changed in Google yourself, and what you put on something else: each stays as you left it. */
function Yours({ result, format }: { result: PlanResult; format: Formatter }) {
  const { changed_in_google: changed, collisions } = result;
  return (
    <>
      {changed.map(({ item_id: id, title, now, deleted }, at) => (
        <p key={`${id} ${String(at)}`}>
          {deleted ? "You had deleted" : "You had moved"} <b>{title}</b>{" "}
          {deleted
            ? "in Google, so I didn't plan it at that time again."
            : now
              ? `to ${spokenWhen(format, now.starts_at)} yourself, so I left it there.`
              : "to a day with no time, so I left it there."}
        </p>
      ))}
      {collisions.map(({ item_id: id, title, starts_at: at }) => (
        <p key={`${id} ${at}`}>
          <b>{title}</b> is at the same time as something else, {spokenWhen(format, at)}. You put it
          there, so I left it.
        </p>
      ))}
    </>
  );
}

function Moved({ name, was, now }: { name: string; was?: string | undefined; now?: string }) {
  return (
    <li className="p-line">
      <span className="min-w-0 grow">{name}</span>
      <span className="small num">
        {was && (
          <>
            <span className="sr-only">{now ? "from" : "removed from"} </span>
            <s className="muted">{was}</s>
          </>
        )}{" "}
        {now && (
          <>
            <span className="sr-only">{was ? "to" : "added"} </span>
            {now}
          </>
        )}
      </span>
    </li>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="p-section">
      <h3>{title}</h3>
      <ul>{children}</ul>
    </section>
  );
}

function Changes({ result, format }: { result: PlanResult; format: Formatter }) {
  const { moved, added, removed } = result;
  const when = (at: string) => shortWhen(format, at);
  return (
    <>
      {moved.length > 0 && (
        <Part title="What moved">
          {moved.map(({ block_id: id, title, was, now }) => (
            <Moved
              key={id}
              name={title}
              was={was ? when(was.starts_at) : undefined}
              now={when(now.starts_at)}
            />
          ))}
        </Part>
      )}
      {added.length > 0 && (
        <Part title="What's new">
          {added.map(({ block_id: id, title, now }) => (
            <Moved key={id} name={title} now={when(now.starts_at)} />
          ))}
        </Part>
      )}
      {removed.length > 0 && (
        <Part title="What went">
          {removed.map(({ item_id: id, title, was }) => (
            <Moved key={`${id} ${was.starts_at}`} name={title} was={when(was.starts_at)} />
          ))}
        </Part>
      )}
    </>
  );
}

/** One undo for the whole plan. */
function UndoPlan({ changeSetId }: { changeSetId: string }) {
  const queryClient = useQueryClient();
  const undo = useUndo();
  const [busy, setBusy] = useState(false);
  const undoIt = async () => {
    setBusy(true);
    await undo(changeSetId);
    await queryClient.invalidateQueries({ queryKey: planQuery.queryKey });
    setBusy(false);
  };
  return (
    <div className="flex flex-wrap gap-2">
      <Button action="undo" disabled={busy} onClick={() => void undoIt()}>
        Undo the plan
      </Button>
    </div>
  );
}

function Planned({ run, result }: { run: PlanRun; result: PlanResult }) {
  const format = useFormat();
  if (run.undone) return <p>You undid this plan, so everything is back where it was.</p>;
  return (
    <>
      <div className="grid gap-2">
        <p>{countsText(result)}</p>
        <Yours result={result} format={format} />
      </div>
      {run.change_set_id && <UndoPlan changeSetId={run.change_set_id} />}
      <Changes result={result} format={format} />
    </>
  );
}

/** "Thursday keeps to your limit", when that was asked. */
const plannedTitle = (format: Formatter, { keep_day: day }: PlanRun) =>
  day
    ? `${format.weekday(format.moment(day, 12 * 60))} keeps to your limit`
    : "Your week is planned";

export function ReplannedPane({ planning }: { planning: Planning }) {
  const format = useFormat();
  const run = planning.view?.last;
  if (!run) return null;
  const { result, finished_at: at } = run;
  const title = !result
    ? "I planned nothing"
    : run.undone
      ? "Plan undone"
      : plannedTitle(format, run);
  return (
    <div className="p-main">
      <div>
        <h2 className="p-panetitle">{title}</h2>
        {at && <p className="muted num">{capital(spokenWhen(format, at))}</p>}
      </div>
      {result ? <Planned run={run} result={result} /> : <p>{endedText(run)}</p>}
      <LeftList />
    </div>
  );
}
