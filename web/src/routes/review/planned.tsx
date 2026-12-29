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

/** The title and the line under it, as the plan goes from not made to running to written. */
function headOf({ review, name, called }: PlanProps, assistant: string) {
  const { run } = review.plan;
  if (run?.status === "running") return { title: name, line: null };
  if (isPlanned(review))
    return {
      title: `${capital(called)} is planned`,
      line: `${fitWords(review)} It is in your ${assistant} calendar.`.trim(),
    };
  return {
    title: name,
    line: run?.undone
      ? "You undid the plan, so everything is back where it was."
      : `Your objectives come first, then the rest of ${called}.`,
  };
}

function ToPlan({ review, called, failed, onPlan }: PlanProps) {
  const { run } = review.plan;
  const why = failed ?? (run && !run.undone ? endedText(run) : null);
  return (
    <>
      {why && <Warning>{why}</Warning>}
      <div>
        <Button variant="primary" action="plan" onClick={onPlan}>
          {run ? "Plan it again" : `Plan ${called}`}
        </Button>
      </div>
    </>
  );
}

function Plan({ review, called }: PlanProps) {
  const format = useFormat();
  const undo = useUndo();
  const [busy, setBusy] = useState(false);
  const days = plannedDays(format, review);
  const changeSet = review.plan.run?.change_set_id;
  return (
    <>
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

export function Planned(props: PlanProps) {
  const { review, called } = props;
  const { title, line } = headOf(props, useAssistant().name);
  return (
    <>
      {/* One title whatever the plan's state: it has the focus when you go on to it */}
      <PartHead title={title}>{line}</PartHead>
      {review.plan.run?.status === "running" ? (
        <Working words={`Planning ${called}`} />
      ) : isPlanned(review) ? (
        <Plan {...props} />
      ) : (
        <ToPlan {...props} />
      )}
    </>
  );
}
