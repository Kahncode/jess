// Today's lists beside your day (daily-0-kit.js, `section` and `row`): what is ready, what Jess is doing, and tomorrow.
// From real runs only; one with nothing in it isn't drawn.

import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";

import type { IconName } from "@/components/actions";
import { Icon } from "@/components/icon";
import { plainText } from "@/lib/markdown";
import { type Automation, automationsQuery, idOf, type Run } from "@/routes/automations/data";
import { planQuery } from "@/routes/week/plan/data";
import { useFormat } from "@/shell/format";
import { arrangeDay } from "./arrange";
import type { DayView } from "./data";

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="sec" aria-label={title}>
      <h2>{title}</h2>
      <div className="today-list">{children}</div>
    </section>
  );
}

export interface RowProps {
  title: string;
  note?: string | undefined;
  right?: string | undefined;
}

function RowWords({ title, note }: RowProps) {
  return (
    <>
      <span>{title}</span>
      {note && <span className="small muted">{note}</span>}
    </>
  );
}

function RowText({ right, ...words }: RowProps) {
  return (
    <>
      <span className="text">
        <RowWords {...words} />
      </span>
      <span className="small muted num">{right}</span>
    </>
  );
}

/** An address of another site opens beside the app. */
const outside = (href: string) =>
  href.startsWith("/") ? {} : { target: "_blank", rel: "noopener noreferrer" };

/** A row that opens what it says; without an address, it only says it. `end`: its buttons, which open nothing. */
export function LinkRow({
  href,
  icon,
  end,
  ...text
}: RowProps & { href?: string | undefined; icon?: IconName | undefined; end?: ReactNode }) {
  const className = icon ? "today-row" : "today-row plain";
  const mark = icon && <Icon name={icon} />;
  if (end) {
    const said = <RowWords {...text} />;
    return (
      <div className={className}>
        {mark}
        {href ? (
          <a className="text" href={href} {...outside(href)}>
            {said}
          </a>
        ) : (
          <span className="text">{said}</span>
        )}
        <span className="flex flex-wrap items-center gap-2">
          {text.right && <span className="small muted num">{text.right}</span>}
          {end}
        </span>
      </div>
    );
  }
  const content = (
    <>
      {mark}
      <RowText {...text} />
    </>
  );
  if (!href) return <div className={className}>{content}</div>;
  return (
    <a className={className} href={href} {...outside(href)}>
      {content}
    </a>
  );
}

const address = (automation: Automation) =>
  `/automations?open=${encodeURIComponent(idOf(automation))}`;

/** The runs that ended today with something to show, the newest first. A reminder has its own card. */
function readyOf(automations: readonly Automation[], isToday: (at: string) => boolean) {
  return automations
    .filter((automation) => automation.kind !== "reminder")
    .flatMap((automation) =>
      automation.runs.flatMap((run) =>
        run.result === "deliver" && run.finished_at && isToday(run.finished_at)
          ? [{ automation, run, at: run.finished_at }]
          : [],
      ),
    )
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

/** The runs under way. */
function doingOf(automations: readonly Automation[]): { automation: Automation; run: Run }[] {
  return automations.flatMap((automation) => {
    const run = automation.runs.find((each) => each.status === "running");
    return run ? [{ automation, run }] : [];
  });
}

const firstLine = (output: string | null) =>
  plainText(output?.trim().split("\n")[0] ?? "") || undefined;

/** What is ready for you, and what Jess is doing. */
export function Motion({ today }: { today: string }) {
  const format = useFormat();
  const { data: automations = [] } = useQuery(automationsQuery);
  const { data: plan } = useQuery(planQuery);
  const ready = readyOf(automations, (at) => format.dayKey(at) === today);
  const doing = doingOf(automations);
  return (
    <>
      {ready.length > 0 && (
        <Section title="Ready for you">
          {ready.map(({ automation, run, at }) => (
            <LinkRow
              key={run.id}
              href={address(automation)}
              icon="check"
              title={automation.name}
              note={firstLine(run.output)}
              right={format.time(at)}
            />
          ))}
        </Section>
      )}
      {(doing.length > 0 || plan?.running) && (
        <Section title="What I'm doing">
          {plan?.running && (
            <LinkRow
              href="/week"
              icon="clock"
              title="Planning your week"
              note={`Since ${format.time(plan.running.created_at)}`}
            />
          )}
          {doing.map(({ automation, run }) => (
            <LinkRow
              key={run.id}
              href={address(automation)}
              icon="clock"
              title={automation.name}
              note={`Since ${format.time(run.started_at)}`}
            />
          ))}
        </Section>
      )}
    </>
  );
}

/** Tomorrow, once today is done: what is planned and your events, with their times, then what else there is to say. */
export function Tomorrow({ view, children }: { view: DayView; children?: ReactNode }) {
  const format = useFormat();
  const rows = arrangeDay(view, format).flatMap((row) => {
    if (row.kind === "trip") return [];
    const name = row.kind === "task" ? row.task.title : row.name;
    return [{ id: row.id, name, note: row.note, time: row.time, length: row.length }];
  });
  if (!rows.length && !children) return null;
  return (
    <Section title="Tomorrow">
      {rows.map(({ id, name, note, time, length }) => (
        <div key={id} className="today-row plain">
          <RowText title={name} note={note} right={length ? `${time}, ${length}` : time} />
        </div>
      ))}
      {children}
    </Section>
  );
}
