// A week with nothing planned (plan-week.js, Nothing planned): how much waits for a time, and Plan my week. On a computer
// it is the pane beside the week; on a phone, a line above the day.

import { useId } from "react";

import { Button, LinkButton } from "@/components/button";
import { Warning } from "@/components/surfaces";
import type { Planning } from "./use-plan";

interface NothingProps {
  planning: Planning;
  /** Why nothing can be planned now. */
  stopped: string | null;
}

function waiting(count: number): string {
  if (count === 0) return "Add a task, and I find it a time.";
  return count === 1
    ? "1 task is waiting for a time."
    : `${String(count)} tasks are waiting for a time.`;
}

/** Plan my week. `why`: the id of what says why it is off. */
function PlanButton({ planning, stopped, why }: NothingProps & { why: string }) {
  const { running, replan } = planning;
  return (
    <Button
      variant={stopped === null ? "primary" : undefined}
      action="plan"
      disabled={running || stopped !== null}
      aria-busy={running}
      aria-describedby={stopped === null ? undefined : why}
      onClick={replan}
    >
      {running ? "Planning…" : "Plan my week"}
    </Button>
  );
}

/** Why nothing can be planned, and what went wrong the last time. */
function Trouble({ planning, stopped, why }: NothingProps & { why: string }) {
  return (
    <>
      {stopped !== null && (
        <p className="small" id={why}>
          {stopped}
        </p>
      )}
      {planning.problem && <Warning>{planning.problem}</Warning>}
    </>
  );
}

export function NothingPane({
  onObjectives,
  ...props
}: NothingProps & { onObjectives: () => void }) {
  const why = useId();
  const { view } = props.planning;
  return (
    <div className="p-main">
      <div>
        <h2 className="p-panetitle">Nothing is planned yet</h2>
        {view && <p className="muted">Your appointments are here. {waiting(view.to_plan)}</p>}
      </div>
      <div className="flex flex-wrap gap-2">
        <PlanButton {...props} why={why} />
      </div>
      <Trouble {...props} why={why} />
      <p className="small muted">
        Pick your <LinkButton onClick={onObjectives}>objectives</LinkButton> first, and I plan them
        before the rest.
      </p>
    </div>
  );
}

/** On a phone, above the day: your appointments stay in sight. Objectives are a tab away. */
export function NothingLine(props: NothingProps) {
  const why = useId();
  const { view } = props.planning;
  return (
    <div className="grid gap-2">
      <div className="flex items-center gap-2">
        <p className="min-w-0 flex-1">
          <b>Nothing is planned yet</b>
          {view && (
            <>
              <br />
              <span className="small muted">{waiting(view.to_plan)}</span>
            </>
          )}
        </p>
        <PlanButton {...props} why={why} />
      </div>
      <Trouble {...props} why={why} />
    </div>
  );
}
