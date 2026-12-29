// Plan my week, in the weekly review (daily-7-review.js): the plan as it was written, what didn't fit with its ways
// out, and one Undo.

import { useState } from "react";

import { Button } from "@/components/button";
import { ActionIcon } from "@/components/icon";
import { Working } from "@/components/progress";
import { Warning } from "@/components/surfaces";
import { useAssistant } from "@/lib/theme";
import { LeftList } from "@/routes/week/plan/left-out";
import { endedText } from "@/routes/week/plan/words";
import { useFormat } from "@/shell/format";
import { useUndo } from "@/shell/undo-context";
import type { Review } from "./data";
import { PartHead } from "./part-head";
import { capital, fitWords, isPlanned, plannedDays } from "./words";

interface PlanProps {
  review: Review;
  name: string;
  called: string;
  /** Why the plan couldn't start. */
  failed: string | null;
  onPlan: () => void;
}

function ToPlan({ review, name, called, failed, onPlan }: PlanProps) {
  const { run } = review.plan;
  const why = failed ?? (run && !run.undone ? endedText(run) : null);
  return (
    <>
      <PartHead title={name}>
        {run?.undone
          ? "You undid the plan, so everything is back where it was."
          : `Your objectives come first, then the rest of ${called}.`}
      </PartHead>
      {why && <Warning>{why}</Warning>}
      <div>
        <Button variant="primary" action="plan" onClick={onPlan}>
          {run ? "Plan it again" : `Plan ${called}`}
        </Button>
      </div>
    </>
  );
}

export function Planned(props: PlanProps) {
  const { review, called, name } = props;
  const format = useFormat();
  const assistant = useAssistant();
  const undo = useUndo();
  const [busy, setBusy] = useState(false);
  const { run } = review.plan;
  if (run?.status === "running")
    return (
      <>
        <PartHead title={name} />
        <Working words={`Planning ${called}`} />
      </>
    );
  if (!run || !isPlanned(review)) return <ToPlan {...props} />;
  const days = plannedDays(format, review);
  const changeSet = run.change_set_id;
  return (
    <>
      <PartHead title={`${capital(called)} is planned`}>
        {`${fitWords(review)} It is in your ${assistant.name} calendar.`.trim()}
      </PartHead>
      {days.length > 0 && (
        <div role="list" aria-label={`The plan of ${called}`}>
          {days.map(({ day, what }) => (
            <div key={day} role="listitem" className="review-row">
              <span className="text">
                <span>{day}</span>
                <span className="small muted">{what}</span>
              </span>
            </div>
          ))}
        </div>
      )}
      <LeftList />
      <div className="flex flex-wrap gap-2">
        {changeSet && (
          <Button
            action="undo"
            disabled={busy}
            onClick={() => {
              setBusy(true);
              void undo(changeSet).finally(() => {
                setBusy(false);
              });
            }}
          >
            Undo the plan
          </Button>
        )}
        <a className="btn" href={`/week?day=${review.week}`}>
          <ActionIcon action="plan" />
          See the week
        </a>
      </div>
    </>
  );
}
