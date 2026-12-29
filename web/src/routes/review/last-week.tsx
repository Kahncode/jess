// Last week, in the weekly review (daily-7-review.js): what came of each objective, with what shows it, and changing
// what you say of it.

import { useState } from "react";

import { ApiError } from "@/api/client";
import { Button, LinkButton } from "@/components/button";
import { Segmented } from "@/components/segmented";
import { Dot, Warning } from "@/components/surfaces";
import { openItems } from "@/routes/projects/writes";
import { useFormat } from "@/shell/format";
import type { How, Review, ReviewWrites, Scored } from "./data";
import { PartHead } from "./part-head";
import { doneOf, HOW, leftOut, whyOf } from "./words";

const SHOWN = 5;
const SAYS = (["done", "partly_done", "not_touched"] as const).map((id) => ({
  id,
  label: HOW[id].word,
}));

/** Those left out all show; of those done, as many as fit in the first few. In the order you chose them. */
function split(objectives: readonly Scored[]): { first: Scored[]; more: Scored[] } {
  let room = SHOWN - objectives.filter(({ how }) => how !== "done").length;
  // One more is shown as itself, not as "1 other"
  if (objectives.length <= SHOWN + 1) room = objectives.length;
  const first = objectives.filter(({ how }) => how !== "done" || room-- > 0);
  return { first, more: objectives.filter((each) => !first.includes(each)) };
}

function failedWords(error: unknown): string {
  const open = openItems(error);
  if (open !== null)
    return `${open === 1 ? "1 task" : `${String(open)} tasks`} under it ${open === 1 ? "is" : "are"} still open, so it isn't done yet.`;
  return error instanceof ApiError && error.code === "review_over"
    ? "This review is over, so nothing changed."
    : "That didn't go through. Try again.";
}

function Row({ scored, writes }: { scored: Scored; writes: ReviewWrites }) {
  const format = useFormat();
  const [changing, setChanging] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const { item, how } = scored;
  const { word, dot } = HOW[how];
  const say = (said: How) => {
    setFailed(null);
    writes.correct(item.id, said).then(
      () => {
        setChanging(false);
      },
      (error: unknown) => {
        setFailed(failedWords(error));
      },
    );
  };
  const why = whyOf(format, scored);
  return (
    <div role="listitem" className="review-row">
      <a className="text" href={`/projects/${encodeURIComponent(item.id)}`}>
        <span>{item.title}</span>
        {why && <span className="small muted">{why}</span>}
      </a>
      <span className="small flex flex-wrap items-center gap-2">
        {changing ? (
          <Segmented
            label={`What came of ${item.title}`}
            segments={SAYS}
            value={how}
            onChange={(said) => {
              say(said as How);
            }}
          />
        ) : (
          <>
            <Dot status={dot} />
            {word}
          </>
        )}
        <Button
          small
          action={changing ? "close" : "edit"}
          aria-label={
            changing ? `Leave ${item.title} as it is` : `Change what I say about ${item.title}`
          }
          onClick={() => {
            setFailed(null);
            setChanging(!changing);
          }}
        >
          {changing ? "Leave it" : "Change"}
        </Button>
      </span>
      {failed && <Warning>{failed}</Warning>}
    </div>
  );
}

export function LastWeek({ review, writes }: { review: Review; writes: ReviewWrites }) {
  const { objectives } = review;
  const [all, setAll] = useState(false);
  const { first, more } = split(objectives);
  const shown = all ? objectives : first;
  return (
    <>
      <PartHead title={doneOf(objectives)}>{leftOut(objectives)}</PartHead>
      <div role="list" aria-label="Last week's objectives">
        {shown.map((scored) => (
          <Row key={scored.item.id} scored={scored} writes={writes} />
        ))}
      </div>
      {!all && more.length > 0 && (
        <div>
          <LinkButton
            onClick={() => {
              setAll(true);
            }}
          >
            Show the {more.length} others, all done
          </LinkButton>
        </div>
      )}
    </>
  );
}
