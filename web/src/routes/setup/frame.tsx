// The frame every step shares (setup-onboarding-2.js): the wordmark, the tally and the count on top, the step, then its
// end: the step's own button, Skip with its note, and Back.

import type { ReactNode } from "react";

import { Button, LinkButton } from "@/components/button";
import type { Action } from "@/components/actions";
import { Progress } from "@/components/progress";
import { useStep } from "@/routes/setup/step";

/** A step's page: where it is in the count, then the step. */
export function SetupFrame({
  at,
  total,
  wide,
  top,
  children,
}: {
  /** Its place, from 0. */
  at: number;
  total: number;
  wide?: boolean | undefined;
  /** The wordmark, or a link out of the wizard made of it. */
  top: ReactNode;
  children: ReactNode;
}) {
  return (
    <main className={wide ? "setup wide" : "setup"}>
      <div className="flex items-center gap-4">
        <span className="grow">{top}</span>
        <Progress done={at} total={total} words={`${String(at + 1)} of ${String(total)}`} />
      </div>
      {children}
    </main>
  );
}

/** What Jess says first: the step's question and why it asks. */
export function Say({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="say">
      <h1>{title}</h1>
      <p>{children}</p>
    </div>
  );
}

/** The end of a step: its button, which submits the step's form, Skip with its note, and Back. */
export function StepEnd({
  go,
  action = "forward",
  skipAction = "skip",
  busy,
}: {
  go: string;
  action?: Action;
  /** What the button in Skip's place does, when it isn't skipping. */
  skipAction?: Action;
  /** While its write is on its way: pressing again does nothing. */
  busy?: boolean;
}) {
  const { step, skip, back } = useStep();
  return (
    <div className="end">
      <Button
        type="submit"
        variant="primary"
        action={action}
        aria-disabled={busy ? true : undefined}
      >
        {go}
      </Button>
      {skip && step.skip && (
        <Button action={skipAction} onClick={skip}>
          {step.skip.label ?? "Skip for now"}
        </Button>
      )}
      {skip && step.skip && step.skip.note && <span className="small muted">{step.skip.note}</span>}
      <span className="grow" />
      {back && <LinkButton onClick={back}>Back</LinkButton>}
    </div>
  );
}
