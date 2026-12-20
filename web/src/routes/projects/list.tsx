// The list by project (plan-projects.js): each project with its progress and its tasks, the tasks on their own, then
// the goals. A row opens its item beside the list; its box finishes it, and it stays where it is.

import { memo } from "react";

import { Icon } from "@/components/icon";
import { useFormat } from "@/shell/format";
import type { Arranged, Group, Item } from "./data";
import { dueDay, length, progressOf, whoOf } from "./words";

export interface RowActions {
  /** In the pane; `replace`: this place in the history again, as moving with the keys does. */
  onOpen: (id: string, replace?: boolean) => void;
  /** Its whole page: Enter on the row already open. */
  onOpenPage: (id: string) => void;
  onToggle: (item: Item) => void;
}

/** Waiting: when to chase. Jess at work: now. */
function whenOf(item: Item, day: (date: string) => string): string {
  if (item.status === "waiting" && item.wait) return `Chase ${day(item.wait.chase_on)}`;
  if (item.owner === "jess" && item.status === "in_progress") return "Working now";
  return "";
}

/** The task's name, with who and when under it on a phone. Enter on the row open shows its whole page. */
function Name({
  item,
  current,
  sub,
  actions,
}: {
  item: Item;
  current: boolean;
  sub: string[];
  actions: RowActions;
}) {
  return (
    <span className="min-w-0 grid">
      <button
        type="button"
        className="p-name"
        onKeyDown={(event) => {
          if (event.key !== "Enter" || !current) return;
          event.preventDefault();
          actions.onOpenPage(item.id);
        }}
      >
        {item.title}
      </button>
      {sub.length > 0 && <span className="p-sub small muted num">{sub.join(" · ")}</span>}
    </span>
  );
}

const Row = memo(function Row({
  item,
  current,
  actions,
}: {
  item: Item;
  current: boolean;
  actions: RowActions;
}) {
  const format = useFormat();
  const day = (date: string) => dueDay(format, date);
  const who = whoOf(item);
  const when = whenOf(item, day);
  const done = item.status === "done";
  const mine = item.owner === "you" && item.status !== "waiting";
  return (
    <div
      className="item p-row"
      data-row={item.id}
      data-state={done ? "done" : "open"}
      aria-current={current ? "true" : undefined}
      onClick={(event) => {
        if (!(event.target as Element).closest(".check")) actions.onOpen(item.id);
      }}
    >
      <button
        type="button"
        className="check"
        aria-pressed={done}
        aria-label={`Done: ${item.title}`}
        disabled={item.status === "dropped"}
        onClick={() => {
          actions.onToggle(item);
        }}
      />
      <Name
        item={item}
        current={current}
        sub={[mine ? "" : who, when].filter(Boolean)}
        actions={actions}
      />
      <span className={mine ? "muted" : undefined}>{who}</span>
      <span className="num">{when}</span>
      <span className="num muted">{item.due ? day(item.due) : ""}</span>
      <span className="num muted">{item.estimate_min ? length(item.estimate_min) : ""}</span>
    </div>
  );
});

function GroupProgress({ project }: { project: Item }) {
  const words = progressOf(project);
  if (!words) return null;
  if (!words.part) return <span className="small muted num">{words.count}</span>;
  const width = words.part.total ? (words.part.done / words.part.total) * 100 : 0;
  return (
    <span className="p-progress">
      <span className="meter" aria-hidden="true">
        <i style={{ width: `${String(width)}%` }} />
      </span>
      <span className="small muted num">{words.count}</span>
    </span>
  );
}

function GroupView({
  group,
  shown,
  actions,
}: {
  group: Group;
  shown: string | undefined;
  actions: RowActions;
}) {
  const format = useFormat();
  const { project } = group;
  const left = project ? progressOf(project)?.left : null;
  return (
    <details className="p-group" open>
      <summary>
        <Icon name="right" />
        <span className="p-title">{project?.title ?? "On its own"}</span>
        {project?.due && (
          <span className="small muted p-due num">Due {dueDay(format, project.due)}</span>
        )}
        <span className="grow" />
        {left && <span className="small muted p-left num">{left}</span>}
        {project && <GroupProgress project={project} />}
        {project && (
          <button
            type="button"
            className="btn sm"
            aria-label={`Open ${project.title}`}
            aria-current={shown === project.id ? "true" : undefined}
            onClick={(event) => {
              event.preventDefault();
              actions.onOpen(project.id);
            }}
          >
            Open
          </button>
        )}
      </summary>
      <div className="items">
        {group.rows.map((item) => (
          <Row key={item.id} item={item} current={item.id === shown} actions={actions} />
        ))}
      </div>
    </details>
  );
}

function GoalRow({ goal, current, onOpen }: { goal: Item; current: boolean; onOpen: () => void }) {
  return (
    <button
      type="button"
      className="p-goal"
      data-row={goal.id}
      aria-current={current ? "true" : undefined}
      onClick={onOpen}
    >
      <span className="p-title">{goal.title}</span>
      <span className="small muted grow">Goal</span>
    </button>
  );
}

export function ProjectList({
  arranged,
  shown,
  actions,
}: {
  arranged: Arranged;
  shown: string | undefined;
  actions: RowActions;
}) {
  return (
    <div>
      {arranged.groups.map((group) => (
        <GroupView
          key={group.project?.id ?? "alone"}
          group={group}
          shown={shown}
          actions={actions}
        />
      ))}
      {arranged.goals.map((goal) => (
        <GoalRow
          key={goal.id}
          goal={goal}
          current={goal.id === shown}
          onOpen={() => {
            actions.onOpen(goal.id);
          }}
        />
      ))}
    </div>
  );
}
