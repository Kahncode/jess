// A goal in the list (plan-projects.js): its number, how far along it is, and, in words, whether it is behind.

import { useQuery } from "@tanstack/react-query";

import { Dot } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import type { Item } from "../data";
import { NextStepLine } from "../next-step";
import { type GoalNumber, goalsQuery } from "./data";
import { shareOf, valueText } from "./words";

function Number({ goal }: { goal: GoalNumber }) {
  const format = useFormat();
  const behind = goal.going === "behind";
  const at = goal.value === null ? "No number yet" : `Now ${valueText(format, goal, goal.value)}`;
  return (
    <span className="small muted num grow">
      Goal. {at}
      {behind && (
        <>
          {" "}
          <span className="p-dot">
            <Dot status="soon" />
            Behind
          </span>
        </>
      )}
    </span>
  );
}

export function GoalRow({
  goal,
  current,
  onOpen,
}: {
  goal: Item;
  current: boolean;
  onOpen: () => void;
}) {
  const { data: goals } = useQuery(goalsQuery);
  const number = goals?.get(goal.id);
  const share = number ? shareOf(number) : null;
  const percent = `${String(Math.floor((share ?? 0) * 100))}%`;
  return (
    <button
      type="button"
      className="p-goal"
      data-row={goal.id}
      aria-current={current ? "true" : undefined}
      onClick={onOpen}
    >
      <span className="p-title">{goal.title}</span>
      {number ? <Number goal={number} /> : <span className="small muted grow">Goal</span>}
      {share !== null && (
        <span className="p-progress">
          <span className="meter" aria-hidden="true">
            <i style={{ width: percent }} />
          </span>
          <span className="small muted num">{percent}</span>
        </span>
      )}
      <NextStepLine item={goal} />
    </button>
  );
}
