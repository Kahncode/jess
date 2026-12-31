// The weekly review (features §10, daily-7-review.js), a page of its own opened from its card in the Inbox: its parts on
// the left and the one you are at beside them, or one at a time on a phone.

import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/button";
import { ActionIcon, Icon } from "@/components/icon";
import { Empty } from "@/components/nav";
import { Dot, Warning } from "@/components/surfaces";
import { usePhone } from "@/lib/phone";
import { useInbox } from "@/routes/inbox/data";
import { spokenDayAt } from "@/routes/inbox/time-words";
import { routinesQuery } from "@/routes/routines/data";
import { PartChat } from "@/routes/routines/part-chat";
import type { ShownPart } from "@/routes/routines/runs";
import { OwnPart } from "@/routes/today/routine-part";
import { dateLine } from "@/routes/today/words";
import { useFormat } from "@/shell/format";
import { Listen } from "@/shell/listen";
import { useFollow } from "@/shell/use-follow";
import { type Review, reviewQuery } from "./data";
import { LastWeek } from "./last-week";
import { LooseEnds } from "./loose-ends";
import { NextWeek } from "./next-week";
import { PartHead } from "./part-head";
import { Planned } from "./planned";
import { type ReviewState, useReview } from "./use-review";
import { isPlanned, nameInside, readOf, subOf } from "./words";

function Steps({ review, state }: { review: Review; state: ReviewState }) {
  const { parts, at, open } = state;
  return (
    <nav className="review-steps" aria-label="Parts of the review">
      {parts.map((part, n) => {
        const sub = n <= at && subOf(review, part);
        return (
          <button
            key={part.id}
            type="button"
            className="list-row ic"
            aria-current={n === at ? "step" : undefined}
            onClick={() => {
              open(part.id);
            }}
          >
            {n < at ? <Icon name="check" /> : <Dot status="idle" />}
            <span>
              {part.name}
              {n < at && <span className="sr-only">, passed</span>}
              {sub && <span className="small muted block">{sub}</span>}
            </span>
          </button>
        );
      })}
    </nav>
  );
}

function Yours({ runId, part }: { runId: string; part: ShownPart }) {
  const { cards } = useInbox();
  return (
    <>
      <PartHead title={part.name}>Your own part. I ask, you answer.</PartHead>
      {part.state === "chat" ? (
        <PartChat runId={runId} part={part} />
      ) : (
        <OwnPart runId={runId} part={part} cards={cards} />
      )}
    </>
  );
}

function Part({ review, state, part }: { review: Review; state: ReviewState; part: ShownPart }) {
  const { writes, called, ticks, failed, plan } = state;
  switch (part.kind) {
    case null:
      return <Yours runId={review.run_id} part={part} />;
    case "review.last_week":
      return <LastWeek review={review} writes={writes} />;
    case "review.loose_ends":
      return <LooseEnds review={review} writes={writes} />;
    case "review.objectives":
      return <NextWeek review={review} name={part.name} called={called} ticks={ticks} />;
    case "review.plan":
      return (
        <Planned
          review={review}
          name={part.name}
          called={called}
          failed={failed}
          onPlan={() => void plan()}
        />
      );
    // Another routine's, put in this one
    default:
      return (
        <>
          <PartHead title={part.name} />
          <ul className="grid gap-2">
            {part.rows.map(({ text, note }, i) => (
              <li key={i}>
                {text}
                {note && <span className="small muted block">{note}</span>}
              </li>
            ))}
          </ul>
        </>
      );
  }
}

/** Going on to the next part, planning the week, or ending the review. */
function Forward({ review, state }: { review: Review; state: ReviewState }) {
  const { part, next, plansNext, busy, called, goOn } = state;
  const planning = review.plan.run?.status === "running";
  // Planning is the step to take where the plan isn't made
  const toPlan = part?.kind === "review.plan" && !planning && !isPlanned(review);
  const label = !next
    ? "Finish the review"
    : plansNext
      ? called === "next week" || called === "this week"
        ? "Plan my week"
        : `Plan ${called}`
      : `Go on to ${nameInside(next.name)}`;
  return (
    <div className="flex flex-wrap gap-2">
      <Button
        variant={toPlan ? undefined : "primary"}
        action={next ? (plansNext ? "plan" : "forward") : "confirm"}
        disabled={busy || (!next && planning)}
        aria-busy={busy}
        onClick={() => void goOn()}
      >
        {label}
      </Button>
      {part?.kind === null && next && (
        <Button action="skip" disabled={busy} onClick={() => void goOn()}>
          Skip it this week
        </Button>
      )}
    </div>
  );
}

function ChangeParts() {
  const { data: routines } = useQuery(routinesQuery);
  const routine = routines?.find(({ shipped }) => shipped === "weekly_review")?.runs_as;
  if (!routine) return null;
  return (
    <a className="btn sm" href={`/automations?open=${encodeURIComponent(`routine:${routine}`)}`}>
      <ActionIcon action="edit" />
      Change the parts
    </a>
  );
}

function Top({ review, state, phone }: { review: Review; state: ReviewState; phone: boolean }) {
  const format = useFormat();
  const { part, parts, at, open } = state;
  const before = parts[at - 1];
  const opened = `${dateLine(format, format.dayKey(review.opened_at))}, ${format.time(review.opened_at)}`;
  const listen = part && (
    <Listen
      id={`review ${review.id} ${part.id}`}
      text={readOf(format, review, part)}
      what="this part"
    />
  );
  if (phone)
    return (
      <>
        {before && (
          <button
            type="button"
            className="link back"
            onClick={() => {
              open(before.id);
            }}
          >
            <Icon name="left" />
            {before.name}
          </button>
        )}
        <div className="today-head">
          <h1>Weekly review</h1>
          <span className="small muted num">
            {at + 1} of {parts.length}
          </span>
          {listen}
        </div>
      </>
    );
  return (
    <div className="today-head">
      <div>
        <h1>Your weekly review</h1>
        <p className="muted">{opened}. Leave when you like, I keep your place.</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {listen}
        <ChangeParts />
      </div>
    </div>
  );
}

function Open({ review, onFinished }: { review: Review; onFinished: () => void }) {
  const phone = usePhone();
  const state = useReview(review, onFinished);
  const { part, page, failed } = state;
  return (
    <>
      <Top review={review} state={state} phone={phone} />
      <div className={phone ? undefined : "review"}>
        {!phone && <Steps review={review} state={state} />}
        <div className="review-part" ref={page}>
          {part && <Part key={part.id} review={review} state={state} part={part} />}
          {/* On the plan, it is said where the plan would be */}
          {failed && part?.kind !== "review.plan" && <Warning>{failed}</Warning>}
          <Forward review={review} state={state} />
        </div>
      </div>
    </>
  );
}

/** Without one to do: it is done, was skipped, or hasn't come yet. `ended`: it just was, here. */
function Over({ review, ended }: { review: Review | null; ended: boolean }) {
  const format = useFormat();
  const box = useRef<HTMLDivElement>(null);
  const { data: routines } = useQuery(routinesQuery);
  useEffect(() => {
    if (ended) box.current?.focus();
  }, [ended]);
  const routine = routines?.find(({ shipped, is_on: on }) => on && shipped === "weekly_review");
  const next = routine?.usual_at && spokenDayAt(format, routine.usual_at);
  const done = review?.state === "done";
  const title = done
    ? "That's the week."
    : review?.state === "skipped"
      ? "You skipped this one."
      : "No weekly review yet.";
  const line = [
    done && isPlanned(review) && "Next week is planned.",
    next && `The next review is ${next}.`,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <div ref={box} tabIndex={-1} role="group" aria-label={title} className="review-over">
      <h1 className="sr-only">Your weekly review</h1>
      <Empty title={title} line={line || undefined} />
    </div>
  );
}

export function ReviewScreen() {
  const follow = useFollow();
  const { data: review, isError, refetch } = useQuery(reviewQuery);
  const [ended, setEnded] = useState(false);
  return (
    <div className="today" onClick={follow}>
      <div className="today-body">
        {review === undefined && isError && (
          <>
            <Warning>I can&apos;t show your review just now.</Warning>
            <div>
              <Button action="run" onClick={() => void refetch()}>
                Try again
              </Button>
            </div>
          </>
        )}
        {review !== undefined &&
          (review?.state === "open" ? (
            <Open
              key={review.id}
              review={review}
              onFinished={() => {
                setEnded(true);
              }}
            />
          ) : (
            <Over review={review} ended={ended} />
          ))}
      </div>
    </div>
  );
}
