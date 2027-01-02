// Where a goal is (plan-item-2-page.js): its number against its target and where it should be by now, its chart once it
// has readings, and a reading added by hand. Without a number, the question that gives it one, the same as in the Inbox.

import { useState } from "react";

import { Button } from "@/components/button";
import { MeasureChart } from "@/components/measure-chart";
import { AnswerList } from "@/routes/inbox/answer-list";
import { useInbox } from "@/routes/inbox/data";
import { useFormat } from "@/shell/format";
import { type Detail } from "../data";
import { OPEN } from "../statuses";
import { chartOf } from "./chart";
import { type Goal, useGoal } from "./data";
import { ReadingForm } from "./reading-form";
import { againstTarget, paceText, shareOf } from "./words";

/** Every goal's own question, by what its card is about (jess/commands/goals/common.py). */
const questionOf = (id: string) => `goals.measure:${id}`;

function Against({ goal }: { goal: Goal }) {
  const format = useFormat();
  const text = againstTarget(format, goal);
  const share = shareOf(goal);
  if (text === null || share === null) return null;
  return (
    <div className="p-big">
      <span className="meter" aria-hidden="true">
        <i style={{ width: `${String(share * 100)}%` }} />
      </span>
      <span className="num">{text}</span>
    </div>
  );
}

/** What it can't say yet, and what would. */
function NoNumber({ goal, onMeasure }: { goal: Goal; onMeasure: () => void }) {
  if (goal.measure)
    return <p className="muted">No reading yet. The first one says where it stands.</p>;
  return (
    <>
      <p className="muted">
        Nothing works towards it yet, so I can&apos;t count the work done. Add a task, or say how to
        measure it.
      </p>
      <div>
        <Button action="edit" onClick={onMeasure}>
          Set a measure
        </Button>
      </div>
    </>
  );
}

function Said({ goal }: { goal: Goal }) {
  const format = useFormat();
  const pace = paceText(format, goal);
  const { measure, read_at: at } = goal;
  const since = at ? ` This one is from ${format.when(at)}.` : "";
  return (
    <>
      {pace && <p className="small muted">{pace}</p>}
      {measure?.cannot_read && (
        <p className="small muted">
          I couldn&apos;t read the number the last time: {measure.cannot_read}.{since}
        </p>
      )}
    </>
  );
}

export function GoalProgress({
  item,
  narrow,
  onMeasure,
}: {
  item: Detail;
  /** Beside the list or on a phone. */
  narrow: boolean;
  onMeasure: () => void;
}) {
  const format = useFormat();
  const goal = useGoal(item);
  const { cards } = useInbox();
  const [adding, setAdding] = useState(false);
  if (!goal) return null;
  const questions = cards.filter(({ card }) => card.matter_key === questionOf(item.id));
  const { measure } = goal;
  const chart = chartOf(format, goal, narrow);
  // The chart says the number and the target itself, unless it is behind: then the meter says by how much
  const meter = !chart || chart.target.at === null || goal.going === "behind";
  const takes = measure !== null && measure.method !== "derived" && OPEN.includes(item.status);
  return (
    <>
      <AnswerList cards={questions} back={`/projects/${item.id}`} />
      {!(goal.value === null && questions.length) && (
        <section className="p-section" aria-label="Progress">
          <div className="flex items-center gap-2">
            <h2 className="grow">Progress</h2>
            {takes && !adding && (
              <Button
                small
                action="add"
                onClick={() => {
                  setAdding(true);
                }}
              >
                Add a reading
              </Button>
            )}
          </div>
          {adding && measure && (
            <ReadingForm
              goal={goal}
              measure={measure}
              onClose={() => {
                setAdding(false);
              }}
            />
          )}
          {goal.value === null && <NoNumber goal={goal} onMeasure={onMeasure} />}
          {meter && <Against goal={goal} />}
          <Said goal={goal} />
          {chart && <MeasureChart {...chart} />}
        </section>
      )}
    </>
  );
}
