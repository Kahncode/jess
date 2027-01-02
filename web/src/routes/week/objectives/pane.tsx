// One objective beside the list, or in its place on a phone (plan-week-1-objectives.js): its facts and its tasks. A plain
// task and one with several tasks differ only in the list of tasks.

import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/button";
import { ActionIcon, Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { type Detail, itemQuery } from "@/routes/projects/data";
import { FinishQuestion } from "@/routes/projects/page/finish-question";
import { KIND_WORD } from "@/routes/projects/page/more";
import { AddUnder, Child } from "@/routes/projects/page/tasks";
import { OPEN } from "@/routes/projects/statuses";
import { dueDay, takesWords } from "@/routes/projects/words";
import { useFormat } from "@/shell/format";
import { LeftOne } from "../plan/left-out";
import type { Objective } from "./data";
import type { Objectives } from "./use-objectives";
import { doneAt, dueOf, plannedAt, takesOf, whenOf } from "./words";

export const PANE_ID = "objective-details";

interface PaneProps {
  objective: Objective;
  week: Objectives;
}

/** Done, Open page, and taking it out of the week, which leaves the item as it is. */
function Buttons({ objective, week }: PaneProps) {
  const [failed, setFailed] = useState(false);
  const { item } = objective;
  const done = week.isDone(objective);
  const remove = () => {
    setFailed(false);
    week.writes.remove(item).then(week.moves.close, () => {
      setFailed(true);
    });
  };
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {!done && (
          <Button variant="primary" action="confirm" onClick={() => void week.toggle(objective)}>
            Done
          </Button>
        )}
        <Link className="btn" to="/projects/$itemId" params={{ itemId: item.id }}>
          <ActionIcon action="show" />
          Open page
        </Link>
        {!done && !week.over && (
          <Button action="later" onClick={remove}>
            Not {week.called.startsWith("the") ? "that week" : week.called}
          </Button>
        )}
      </div>
      {failed && <Warning>That didn&apos;t go through. Try again.</Warning>}
    </>
  );
}

function Facts({ objective, week, task }: PaneProps & { task: Detail | undefined }) {
  const format = useFormat();
  const { item, parent } = objective;
  const due = dueOf(item);
  const facts: [string, ReactNode][] = [
    [objective.state === "done" ? "Done" : "Planned", whenOf(format, objective, week.now)],
    ["Due", due && dueDay(format, due, week.now)],
    [
      "Takes",
      (task && !item.progress?.estimate_total_min ? takesWords(task) : null) ?? takesOf(item),
    ],
    [
      "Part of",
      parent && (
        <Link className="link" to="/projects/$itemId" params={{ itemId: parent.id }}>
          {parent.title}
        </Link>
      ),
    ],
  ];
  return (
    <dl className="p-facts">
      {facts.map(
        ([term, value]) =>
          value && (
            <div key={term}>
              <dt>{term}</dt>
              <dd className="num">{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}

function DoneTask({ title, when }: { title: string; when: string | undefined }) {
  return (
    <div className="item p-small" data-state="done">
      <Icon name="check" />
      <span className="grow">
        <span className="sr-only">Done: </span>
        <span className="name">{title}</span>
      </span>
      <span className="small muted num">{when}</span>
    </div>
  );
}

/** Its tasks, open first, each with when it is planned or was done; Add makes a single task one with several. */
function Tasks({ objective, week, item }: PaneProps & { item: Detail }) {
  const format = useFormat();
  const [adding, setAdding] = useState(false);
  const shown = item.children.filter((child) => child.status !== "dropped");
  const isOpen = (child: Detail["children"][number]) => OPEN.includes(child.status);
  const whenOfChild = (child: Detail["children"][number]) => {
    if (child.done_at) return doneAt(format, child.done_at, week.now);
    const planned = objective.planned.find((each) => each.item_id === child.id);
    return planned && plannedAt(format, planned, week.now);
  };
  return (
    <section className="p-section" aria-label="Tasks">
      <div className="flex items-center gap-2">
        <h3 className="grow">Tasks</h3>
        <Button
          small
          action="add"
          aria-label="Add a task"
          aria-expanded={adding}
          onClick={() => {
            setAdding(!adding);
          }}
        >
          Add
        </Button>
      </div>
      {adding && (
        <AddUnder
          item={item}
          label="Add a task"
          onClose={() => {
            setAdding(false);
          }}
        />
      )}
      {shown.length > 0 ? (
        <div>
          {shown.filter(isOpen).map((child) => (
            <Child
              key={child.id}
              child={child}
              finish={week.finish}
              when={whenOfChild(child)}
              onOpen={week.moves.openPage}
            />
          ))}
          {shown
            .filter((child) => !isOpen(child))
            .map((child) => (
              <DoneTask key={child.id} title={child.title} when={whenOfChild(child)} />
            ))}
        </div>
      ) : (
        <p className="small muted">Only this one. Add tasks if it takes several steps.</p>
      )}
    </section>
  );
}

export function ObjectivePane({ objective, week }: PaneProps) {
  const { id, title } = objective.item;
  const { data: item } = useQuery(itemQuery(id));
  const { asking, failed } = week.finish;
  return (
    <div className="p-main">
      <div>
        <h2 className="p-panetitle" id={PANE_ID} tabIndex={-1}>
          {title}
        </h2>
        <p className="small muted">Objective for {week.called}</p>
      </div>
      <Buttons objective={objective} week={week} />
      {asking && (asking.id === id || item?.children.some((child) => child.id === asking.id)) && (
        <FinishQuestion
          open={asking.open}
          word={asking.id === id ? KIND_WORD[objective.item.preset] : "task"}
          finish={week.finish}
        />
      )}
      {failed && <Warning>{failed}</Warning>}
      {!week.isDone(objective) && !week.over && <LeftOne itemId={id} />}
      <Facts objective={objective} week={week} task={item} />
      {item && !week.isDone(objective) && <Tasks objective={objective} week={week} item={item} />}
    </div>
  );
}
