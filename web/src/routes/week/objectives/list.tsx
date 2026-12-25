// The week's objectives (plan-week-1-objectives.js): each with when it is planned, its due date and its length, in
// columns on a computer, under its name on a phone. A row opens its objective; its box finishes it.

import { Icon } from "@/components/icon";
import { Dot } from "@/components/surfaces";
import { drawDone, rubOut } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";
import { dueDay } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import type { Objective } from "./data";
import type { Objectives } from "./use-objectives";
import { dueOf, isPressing, takesOf, tasksOf, whenOf } from "./words";

interface RowProps {
  objective: Objective;
  week: Objectives;
}

/** Its box; a tick alone in the list of what was done before. */
function Box({ objective, week }: RowProps) {
  const { item, state } = objective;
  const done = week.isDone(objective);
  if (done && state === "done" && !week.kept.has(item.id)) return <Icon name="check" />;
  return (
    <button
      type="button"
      className="check"
      aria-pressed={done}
      aria-label={`Done: ${item.title}`}
      onClick={() => void week.toggle(objective)}
    />
  );
}

/** A column's value, said with the column's name. */
function Cell({ name, value, soon }: { name: string; value: string; soon?: boolean }) {
  return (
    <span className={name === "Planned" ? "num" : "num muted"}>
      {value && (
        <span className="p-dot">
          {soon && <Dot status="soon" />}
          <span>
            <span className="sr-only">{name}: </span>
            {value}
          </span>
        </span>
      )}
    </span>
  );
}

function useRow({ objective, week }: RowProps) {
  const format = useFormat();
  const { item, parent } = objective;
  const due = dueOf(item);
  return {
    when: whenOf(format, objective, week.now),
    due: due ? dueDay(format, due, week.now) : "",
    soon: isPressing(objective, week.today),
    takes: takesOf(item),
    tasks: tasksOf(item),
    parent: parent?.title ?? "",
  };
}

const joined = (parts: string[], by: string) => parts.filter(Boolean).join(by);

function Row({ objective, week }: RowProps) {
  const { item } = objective;
  const { when, due, soon, takes, tasks, parent } = useRow({ objective, week });
  const { phone } = week;
  const done = week.isDone(objective);
  const { ref } = useDrawn<HTMLDivElement, boolean>(done, (marks, row, was) => {
    // What was done before the list showed has its tick, not a drawing
    if (was === undefined && !week.kept.has(item.id)) return;
    if (done) drawDone(marks, row);
    else rubOut(marks, row);
  });
  const sub = phone
    ? joined([when, tasks, due && `due ${due}`], " · ")
    : joined([parent, tasks], ", ");
  const current = week.opened?.item.id === item.id;
  return (
    <div
      ref={ref}
      className={phone ? "item p-small p-objective" : "item p-objective p-goalrow"}
      role="listitem"
      data-row={item.id}
      data-state={done ? "done" : "open"}
      aria-current={current ? "true" : undefined}
      onClick={(event) => {
        if (!(event.target as Element).closest(".check")) week.moves.open(item.id);
      }}
    >
      <Box objective={objective} week={week} />
      <span className="grid grow">
        {/* Enter on the one open shows its page: a first press opened it */}
        <button
          type="button"
          className="p-name"
          onKeyDown={(event) => {
            if (event.key !== "Enter" || !current) return;
            event.preventDefault();
            week.moves.openPage(item.id);
          }}
        >
          <span className="name">{item.title}</span>
        </button>
        {sub && <span className={phone ? "small muted num" : "small muted"}>{sub}</span>}
      </span>
      {!phone && (
        <>
          <Cell name="Planned" value={when} />
          <Cell name="Due" value={due} soon={soon} />
          <Cell name="Takes" value={takes} />
        </>
      )}
    </div>
  );
}

export function ObjectiveList({ week }: { week: Objectives }) {
  return (
    <>
      {!week.phone && (
        <div className="p-goalrow p-columns small muted" aria-hidden="true">
          <span />
          <span>Objective</span>
          <span>Planned</span>
          <span>Due</span>
          <span>Takes</span>
        </div>
      )}
      {week.groups.map(({ title, rows }) => (
        <section key={title} aria-label={title}>
          <h2 className="label">{title}</h2>
          <div className="items" role="list" aria-label={title}>
            {rows.map((objective) => (
              <Row key={objective.item.id} objective={objective} week={week} />
            ))}
          </div>
        </section>
      ))}
    </>
  );
}
