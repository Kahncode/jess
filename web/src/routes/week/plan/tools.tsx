// The Week's own buttons, beside moving between weeks (plan-week.js): what didn't fit, and Replan.

import { useId } from "react";

import { Button } from "@/components/button";
import type { Planning } from "./use-plan";

export interface PlanToolsProps {
  planning: Planning;
  /** Why nothing can be planned now, such as a calendar that can't be read. */
  stopped: string | null;
  /** Nothing is planned: what is open offers to plan the week, so there is no Replan here. */
  empty: boolean;
  onLeft: () => void;
}

export function PlanTools({ planning, stopped, empty, onLeft }: PlanToolsProps) {
  const why = useId();
  const left = planning.view?.did_not_fit.length ?? 0;
  return (
    <>
      {left > 0 && (
        <Button small action="sort" onClick={onLeft}>
          {left} didn&apos;t fit
        </Button>
      )}
      {!empty && (
        <Button
          small
          action="plan"
          disabled={planning.running || stopped !== null}
          aria-busy={planning.running}
          aria-describedby={stopped === null ? undefined : why}
          title={stopped ?? undefined}
          onClick={planning.replan}
        >
          {planning.running ? "Planning…" : "Replan"}
        </Button>
      )}
      {stopped !== null && (
        <span id={why} hidden>
          {stopped}
        </span>
      )}
      <span className="sr-only" role="status">
        {planning.running ? "Planning your week" : ""}
      </span>
    </>
  );
}
