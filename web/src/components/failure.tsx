import { type ReactNode, useId } from "react";

import { AnswerButtons } from "@/components/answer-buttons";
import type { ButtonAnswer } from "@/components/decision";
import { Dot } from "@/components/surfaces";
import { useAnswer } from "@/components/use-answer";

export interface FailureProps {
  /** What failed, in words: "The invoice check failed twice". */
  title: string;
  /** What it means for you and what happens next: text, or Jess's Markdown already made into elements. */
  why?: ReactNode;
  /** The answers, plain buttons: "Try it now", "Stop reminding me", each with its icon. */
  answers: ButtonAnswer[];
  /** Runs on the press: the answer counts at once. */
  onAnswer: (answer: string) => void;
  /** Runs once the beat has played: the next card takes this one's place. */
  onDone?: ((answer: string) => void) | undefined;
}

/** Something Jess does that keeps failing (voice: Failures): its failed mark, what that means, and its answers. */
export function FailureCard({ title, why, answers, onAnswer, onDone }: FailureProps) {
  const heading = useId();
  const { card, answer, beat, press } = useAnswer(onAnswer, onDone);
  return (
    <section ref={card} className="card" aria-labelledby={heading}>
      <div className="flex items-center gap-2">
        <Dot status="failed" />
        <h3 id={heading}>{title}</h3>
      </div>
      {typeof why === "string" ? <p>{why}</p> : why}
      <AnswerButtons answers={answers} answer={answer} beat={beat} onPress={press} />
    </section>
  );
}
