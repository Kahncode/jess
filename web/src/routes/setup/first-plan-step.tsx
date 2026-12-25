// Onboarding, First plan (setup-onboarding-2.js): the rest of the week, planned from your tasks and shown. It goes in your
// calendar on your yes alone. With nothing to plan, or nowhere to put it, the step says so and goes on.

import type { ReactNode, SubmitEvent } from "react";

import { Card, Warning } from "@/components/surfaces";
import { length } from "@/routes/projects/words";
import { type FirstPlan, useFirstPlan } from "@/routes/setup/first-plan/use-first-plan";
import { noteOf, type PlannedBlock, waitingText } from "@/routes/setup/first-plan/words";
import { Say, StepEnd } from "@/routes/setup/frame";
import { StepContext, useStep, useStepSubmit } from "@/routes/setup/step";
import type { PlanResult } from "@/routes/week/plan/data";
import { useFormat } from "@/shell/format";

const TITLE = "Your first plan";
const MINUTE = 60_000;

function BlockLine({ block }: { block: PlannedBlock }) {
  const format = useFormat();
  const { starts_at: start, ends_at: end } = block.now;
  const note = noteOf(block);
  return (
    <div className="line time" role="listitem">
      <span className="num muted">{format.time(start)}</span>
      <span>
        {block.title}
        {note && (
          <>
            <br />
            <span className="small muted">{note}</span>
          </>
        )}
      </span>
      <span className="small muted num">
        {length(Math.round((Date.parse(end) - Date.parse(start)) / MINUTE))}
      </span>
    </div>
  );
}

function Days({ blocks }: { blocks: readonly PlannedBlock[] }) {
  const format = useFormat();
  const days = new Map<string, PlannedBlock[]>();
  for (const block of blocks) {
    const key = format.dayKey(block.now.starts_at);
    days.set(key, [...(days.get(key) ?? []), block]);
  }
  return [...days].map(([key, those]) => {
    const [first] = those;
    const day = first && format.day(first.now.starts_at);
    return (
      <div className="sec" key={key}>
        <h3>{day}</h3>
        <div className="lines" role="list" aria-label={day}>
          {those.map((block) => (
            <BlockLine key={block.block_id} block={block} />
          ))}
        </div>
      </div>
    );
  });
}

const blocksOf = ({ added, moved }: PlanResult) =>
  [...added, ...moved].sort((a, b) => Date.parse(a.now.starts_at) - Date.parse(b.now.starts_at));

function Shown({ id, result, keep }: { id: string; result: PlanResult; keep: Keep }) {
  const { submit, busy, refused } = useStepSubmit(
    () => keep(id),
    () => "That didn't work. Try again.",
  );
  return (
    <form className="contents" onSubmit={submit}>
      <Say title={TITLE}>
        I left room on purpose: I don&apos;t know yet how long things take you.
      </Say>
      {refused && <Warning>{refused}</Warning>}
      <Card>
        <Days blocks={blocksOf(result)} />
        <p className="small muted">
          {[waitingText(result.did_not_fit), "Nothing is in your calendar yet."]
            .filter(Boolean)
            .join(" ")}
        </p>
      </Card>
      <StepEnd go="Put it in my calendar" action="plan" skipAction="later" busy={busy} />
    </form>
  );
}

type Keep = ReturnType<typeof useFirstPlan>["keep"];

const submits = (run: () => void) => (event: SubmitEvent<HTMLFormElement>) => {
  event.preventDefault();
  run();
};

/** Nothing to say yes to: the step goes on, and Settings keeps it for later unless it is done. */
function GoOn({ done, children }: { done?: boolean; children: ReactNode }) {
  const flow = useStep();
  return (
    <form className="contents" onSubmit={submits(done ? flow.next : (flow.skip ?? flow.next))}>
      <Say title={TITLE}>{children}</Say>
      <StepContext value={{ ...flow, skip: null }}>
        <StepEnd go="Continue" />
      </StepContext>
    </form>
  );
}

function Planning() {
  return (
    <form className="contents" onSubmit={submits(() => undefined)}>
      <Say title={TITLE}>
        <span role="status">Planning the rest of your week from your tasks…</span>
      </Say>
      <StepEnd go="Put it in my calendar" action="plan" skipAction="later" busy />
    </form>
  );
}

function Failed({ why, show }: { why: string; show: () => Promise<void> }) {
  return (
    <form className="contents" onSubmit={submits(() => void show())}>
      <Say title={TITLE}>I couldn&apos;t make it this time. It can wait.</Say>
      <Warning>{why}</Warning>
      <StepEnd go="Try again" action="plan" skipAction="later" />
    </form>
  );
}

function View({
  plan,
  show,
  keep,
}: { plan: FirstPlan } & Omit<ReturnType<typeof useFirstPlan>, "plan">) {
  switch (plan.view) {
    case "planning":
      return <Planning />;
    case "kept":
      return <GoOn done>It is in your calendar. Move anything in the Week, or replan there.</GoOn>;
    case "nothing":
      return <GoOn>{plan.why}</GoOn>;
    case "failed":
      return <Failed why={plan.why} show={show} />;
    case "shown":
      if (!blocksOf(plan.result).length)
        return <GoOn>Nothing has a time yet. {waitingText(plan.result.did_not_fit)}</GoOn>;
      return <Shown id={plan.id} result={plan.result} keep={keep} />;
  }
}

export function FirstPlanStep() {
  return <View {...useFirstPlan()} />;
}
