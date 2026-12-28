// The list by project (plan-projects.js): each project with its progress and its tasks, the tasks on their own, then
// the goals. A row opens its item beside the list; its box finishes it, and it stays where it is.

import { memo } from "react";

import { Icon } from "@/components/icon";
import { drawDone, nextTakesPlace, rubOut } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";
import { useFormat } from "@/shell/format";
import { useAssistant } from "@/lib/theme";
import type { Arranged, Group, Item } from "./data";
import { NextStepLine } from "./next-step";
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
        <span className="name">{item.title}</span>
      </button>
      <NextStepLine item={item} />
      {sub.length > 0 && <span className="p-sub small muted num">{sub.join(" · ")}</span>}
    </span>
  );
}

/**
 * A repeating one ticked is drawn done, then its next time takes its place; if it didn't go through, the marks are
 * rubbed out.
 */
function useTick(item: Item, ticked: boolean) {
  const current = item.occurrence?.id ?? "";
  return useDrawn<HTMLDivElement, string>(
    ticked ? `ticked:${current}` : current,
    (marks, row, was) => {
      if (was === undefined) return;
      if (ticked) drawDone(marks, row);
      else if (was === `ticked:${current}`) rubOut(marks, row);
      else if (was.startsWith("ticked:")) void nextTakesPlace(marks, row);
    },
  ).ref;
}

interface RowProps {
  item: Item;
  current: boolean;
  /** A repeating one whose current time was just ticked. */
  ticked: boolean;
  actions: RowActions;
}

const Row = memo(function Row({ item, current, ticked, actions }: RowProps) {
  const format = useFormat();
  const ref = useTick(item, ticked);
  const day = (date: string) => dueDay(format, date);
  const { name } = useAssistant();
  const who = whoOf(item, name);
  const when = whenOf(item, day);
  const done = item.status === "done" || ticked;
  const mine = item.owner === "you" && item.status !== "waiting";
  const due = item.occurrence?.due_on ?? item.due;
  return (
    <div
      ref={ref}
      className="item p-row"
      data-row={item.id}
      data-state={item.status === "done" ? "done" : "open"}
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
      <span className="num muted">{due ? day(due) : ""}</span>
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

interface GroupProps {
  group: Group;
  shown: string | undefined;
  ticked: ReadonlySet<string>;
  actions: RowActions;
}

function GroupView({ group, shown, ticked, actions }: GroupProps) {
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
      {project && <NextStepLine item={project} />}
      <div className="items">
        {group.rows.map((item) => (
          <Row
            key={item.id}
            item={item}
            current={item.id === shown}
            ticked={ticked.has(item.id)}
            actions={actions}
          />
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
      <NextStepLine item={goal} />
    </button>
  );
}

export function ProjectList({
  arranged,
  shown,
  ticked,
  actions,
}: {
  arranged: Arranged;
  shown: string | undefined;
  ticked: ReadonlySet<string>;
  actions: RowActions;
}) {
  return (
    <div>
      {arranged.groups.map((group) => (
        <GroupView
          key={group.project?.id ?? "alone"}
          group={group}
          shown={shown}
          ticked={ticked}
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
