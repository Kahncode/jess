import { type ReactNode, useId } from "react";

import { AnswerButtons } from "@/components/answer-buttons";
import type { ButtonAnswer } from "@/components/decision";
import { Icon } from "@/components/icon";
import { useAnswer } from "@/components/use-answer";

export interface InjectionProps {
  title: string;
  /** What Jess did about it: "I took nothing from it." */
  line: ReactNode;
  /** Where the text was found and from whom: plain text, each by its name. */
  facts: [string, string][];
  /** Someone else's words: only ever text, whatever is in them, so no link or tag in them works. */
  passage: string;
  answers: ButtonAnswer[];
  onAnswer: (answer: string) => void;
  onDone?: ((answer: string) => void) | undefined;
}

/**
 * A text that seems to give Jess orders: a loud card of its own, never the approval's frame, as nothing leaves Jess and
 * that frame never holds someone else's words (D44).
 */
export function InjectionCard(props: InjectionProps) {
  const { title, line, facts, passage, answers, onAnswer, onDone } = props;
  const heading = useId();
  const says = useId();
  const { card, answer, beat, press } = useAnswer(onAnswer, onDone);
  return (
    <section ref={card} className="card loud" aria-labelledby={heading}>
      <div className="title">
        <Icon name="warn" />
        <h3 id={heading}>{title}</h3>
      </div>
      {typeof line === "string" ? <p>{line}</p> : line}
      <dl className="facts">
        {facts.map(([name, value]) => (
          <div key={name} className="contents">
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="sec">
        <h3 id={says}>What it says</h3>
        <blockquote className="card outside passage" aria-labelledby={says}>
          {passage}
        </blockquote>
      </div>
      <AnswerButtons answers={answers} answer={answer} beat={beat} onPress={press} />
    </section>
  );
}
