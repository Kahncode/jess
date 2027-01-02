// Beside the cards the time engine raises (daily-1-reminders.js): a reminder's task, and why it is late when it is;
// what was missed while Jess was offline, and the reminders that came anyway; what happened to a routine that keeps
// failing, with its technical reason behind "Show work".

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { ShowWork } from "@/components/chat";
import { Line, Lines } from "@/components/surfaces";
import type { Formatter } from "@/lib/format";
import { type Card, isBackupFailure, isRestoreTest } from "@/routes/inbox/data";
import { takesWords } from "@/routes/projects/words";
import { besideOf, type BesideOf, timeOrWhen } from "@/routes/inbox/time-words";
import { backupsQuery, everyText } from "@/routes/settings/backups-data";
import { useFormat } from "@/shell/format";

export function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="sec">
      <h3>{title}</h3>
      {children}
    </section>
  );
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="facts">
      {rows.map(([name, value], i) => [
        <dt key={`dt:${String(i)}`}>{name}</dt>,
        <dd key={`dd:${String(i)}`}>{value}</dd>,
      ])}
    </dl>
  );
}

function Reminder({ beside, format }: { beside: BesideOf<"reminder">; format: Formatter }) {
  const takes = takesWords(beside);
  const task: [string, string][] = [
    ...(takes ? [["Takes", takes] as [string, string]] : []),
    ["Project", beside.project ?? "On its own"],
  ];
  return (
    <>
      <Part title="The task">
        <Facts rows={task} />
      </Part>
      {beside.late_until ? (
        <Part title="Why it is late">
          <Facts
            rows={[
              ["Due", format.when(beside.due_at)],
              ["I was offline", `Until ${timeOrWhen(format, beside.late_until)}`],
            ]}
          />
        </Part>
      ) : (
        <p className="small muted">
          You set this reminder on {format.shortDay(beside.set_at)}.{" "}
          <Link className="link" to="/projects/$itemId" params={{ itemId: beside.item_id }}>
            Change it
          </Link>
        </p>
      )}
    </>
  );
}

function list(times: string[]): string {
  return times.length > 1
    ? `${times.slice(0, -1).join(", ")} and ${times.at(-1) ?? ""}`
    : times.join("");
}

function Missed({ beside, format }: { beside: BesideOf<"missed">; format: Formatter }) {
  const late = beside.late_reminders.map((at) => timeOrWhen(format, at));
  return (
    <>
      <Part title="What was missed">
        <Lines>
          {beside.things.map((thing) => (
            <Line
              key={`${thing.name}:${thing.due_at}`}
              main={thing.name}
              end={<span className="small muted num">Due {timeOrWhen(format, thing.due_at)}</span>}
            />
          ))}
        </Lines>
      </Part>
      {late.length > 0 && (
        <Part title="Not here">
          <p className="muted">
            Your {late.length > 1 ? "reminders" : "reminder"} for {list(late)} came when I was back.
            Reminders always come, however late.
          </p>
        </Part>
      )}
    </>
  );
}

function Failure({
  beside,
  format,
  backups,
  comes,
}: {
  beside: BesideOf<"failure">;
  format: Formatter;
  /** It is the backups' copy to the bucket: how often, in words. */
  backups: string | undefined;
  /** When it is tried again, in words, when Jess has no time for it: the server does it. */
  comes: string | undefined;
}) {
  const next = beside.next_at
    ? `${timeOrWhen(format, beside.next_at)}, then ${backups ?? "at each time it is due"}`
    : (comes ?? "It has no next time");
  const last: [string, string][] =
    backups && beside.last_worked_at
      ? [["Last one there", format.when(beside.last_worked_at)]]
      : [];
  const lastAt = timeOrWhen(format, beside.last_at);
  const tried =
    beside.tries === 1 ? `Once, ${lastAt}` : `${String(beside.tries)} times, last at ${lastAt}`;
  return (
    <>
      <Part title="What happened">
        <Facts
          rows={[
            ["Failing since", format.when(beside.since)],
            ["Tried", tried],
            ...last,
            ["Next try", next],
          ]}
        />
      </Part>
      {beside.work && <ShowWork steps={beside.work.split("\n").filter((line) => line.trim())} />}
    </>
  );
}

/** Beside the card open, when the time engine raised it. */
export function TimeAside({ card }: { card: Card }) {
  const format = useFormat();
  const reminder = besideOf(card, "reminder");
  const missed = besideOf(card, "missed");
  const failure = besideOf(card, "failure");
  const ofBackups = isBackupFailure(card);
  const { data: backups } = useQuery({ ...backupsQuery, enabled: ofBackups });
  const every = everyText(backups?.off_site_every_minutes ?? 60).toLowerCase();
  if (!reminder && !missed && !failure) return null;
  return (
    <aside className="inbox-aside">
      {reminder && <Reminder beside={reminder} format={format} />}
      {missed && <Missed beside={missed} format={format} />}
      {failure && (
        <Failure
          beside={failure}
          format={format}
          backups={ofBackups ? every : undefined}
          comes={isRestoreTest(card) ? "On the 1st of the month" : undefined}
        />
      )}
    </aside>
  );
}
