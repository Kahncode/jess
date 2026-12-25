// A week with nothing planned (plan-week.js, Nothing planned): how much waits for a time, and Plan my week.

import { useId } from "react";

import { Button, LinkButton } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Planning } from "./use-plan";

export interface NothingPaneProps {
  planning: Planning;
  /** Why nothing can be planned now. */
  stopped: string | null;
  onObjectives: () => void;
}

function waiting(count: number): string {
  if (count === 0) return "Add a task, and I find it a time.";
  return count === 1
    ? "1 task is waiting for a time."
    : `${String(count)} tasks are waiting for a time.`;
}

export function NothingPane({ planning, stopped, onObjectives }: NothingPaneProps) {
  const why = useId();
  const { view, running, problem } = planning;
  return (
    <div className="p-main">
      <div>
        <h2 className="p-panetitle">Nothing is planned yet</h2>
        {view && <p className="muted">Your appointments are here. {waiting(view.to_plan)}</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          variant={stopped === null ? "primary" : undefined}
          action="plan"
          disabled={running || stopped !== null}
          aria-busy={running}
          aria-describedby={stopped === null ? undefined : why}
          onClick={planning.replan}
        >
          {running ? "Planning…" : "Plan my week"}
        </Button>
      </div>
      {stopped !== null && (
        <p className="small" id={why}>
          {stopped}
        </p>
      )}
      {problem && <Warning>{problem}</Warning>}
      <p className="small muted">
        Pick your <LinkButton onClick={onObjectives}>objectives</LinkButton> first, and I plan them
        before the rest.
      </p>
    </div>
  );
}
