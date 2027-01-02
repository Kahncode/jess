// What gets a goal there (plan-item-2-page.js): its key results with their own numbers, what repeats for it, and the
// projects and tasks that serve it from elsewhere.

import { useQuery } from "@tanstack/react-query";

import { Dot } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import { type Detail, itemQuery } from "../data";
import { isLate, repeatsFact } from "../repeats";
import { dueDay, length, progressLine, stateOf } from "../words";
import { type Goal, type GoalNumber, useGoal } from "./data";
import { doneOfLast, isHabit } from "./habits";
import { againstTarget, standing } from "./words";

function Row({
  name,
  note,
  right,
  onOpen,
}: {
  name: string;
  note: string;
  right: React.ReactNode;
  onOpen: () => void;
}) {
  return (
    <li className="p-line">
      <span className="min-w-0 grid grow">
        <button type="button" className="p-name" onClick={onOpen}>
          {name}
        </button>
        {note && <span className="small muted num">{note}</span>}
      </span>
      <span className="small muted num">{right}</span>
    </li>
  );
}

function KeyResult({ goal, onOpen }: { goal: GoalNumber; onOpen: () => void }) {
  const format = useFormat();
  const { dot, words } = standing(format, goal);
  return (
    <Row
      name={goal.title}
      note={againstTarget(format, goal) ?? ""}
      right={
        <span className="p-dot">
          <Dot status={dot} />
          {goal.going === "behind" ? "Behind" : words}
        </span>
      }
      onOpen={onOpen}
    />
  );
}

/** One that serves it: a habit with how often it was done, a project with its progress, or a task. */
function Served({ id, title, onOpen }: { id: string; title: string; onOpen: () => void }) {
  const format = useFormat();
  const { data: item } = useQuery(itemQuery(id));
  const series = item?.repeat.series;
  const long = item?.estimate_min ? length(item.planned_min ?? item.estimate_min) : null;
  const notes = series
    ? [repeatsFact(format, series), long]
    : [item && progressLine(item)?.text, item?.due && `Due ${dueDay(format, item.due)}`, long];
  return (
    <Row
      name={title}
      note={notes.filter(Boolean).join(", ")}
      right={
        item &&
        (series
          ? doneOfLast(item.repeat.occurrences, (one) => isLate(format, one))
          : stateOf(item).words)
      }
      onOpen={onOpen}
    />
  );
}

const keyResults = (goal: Goal | undefined) => goal?.key_results ?? [];

export function ServingPart({ item, onOpen }: { item: Detail; onOpen: (id: string) => void }) {
  const goal = useGoal(item);
  const inside = item.children.filter((child) => isHabit(child) && child.status !== "dropped");
  const linked = item.links
    .filter(({ kind, direction }) => kind === "serves" && direction === "from")
    .map((link) => link.item);
  const results = keyResults(goal);
  if (!results.length && !inside.length && !linked.length) return null;
  const open = (id: string) => () => {
    onOpen(id);
  };
  return (
    <section className="p-section" aria-label="What gets you there">
      <h2>What gets you there</h2>
      <ul>
        {results.map((each) => (
          <KeyResult key={each.id} goal={each} onOpen={open(each.id)} />
        ))}
        {[...inside, ...linked].map(({ id, title }) => (
          <Served key={id} id={id} title={title} onOpen={open(id)} />
        ))}
      </ul>
    </section>
  );
}
