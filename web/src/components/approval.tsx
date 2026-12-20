import type { ReactNode } from "react";

import { Button } from "@/components/button";
import type { ButtonAnswer } from "@/components/decision";
import { Icon } from "@/components/icon";
import { useAnswer } from "@/components/use-answer";

export interface ApprovalFact {
  name: string;
  /** From the real action, never from a model: the address it goes to, the account it goes from. */
  value: string;
}

export interface ApprovalProps {
  /** What the action is: "Send this email". */
  title: string;
  facts: ApprovalFact[];
  /** The content being approved, such as an email's text: quoted on sunken paper, inside the frame. */
  quoted?: { name: string; text: string };
  /** What code found to look at first, such as notes from one client going to another. */
  warning?: ReactNode;
  answers: ButtonAnswer[];
  /** When it expires and what no answer means, already written. */
  foot: string;
  onAnswer: (answer: string) => void;
  onDone?: (answer: string) => void;
}

/**
 * An approval: the ink frame with its title bar, the facts as a list, then plain buttons. One press, no pencil, no
 * bounce. The frame is reserved (D44): only this component may use the `approval` class, for cards that code builds
 * from a real action (web/tests/rules.test.ts). It renders no model text and no outside content but the quoted one.
 */
export function ApprovalCard({
  title,
  facts,
  quoted,
  warning,
  answers,
  foot,
  onAnswer,
  onDone,
}: ApprovalProps) {
  const { card, answer, beat, press } = useAnswer(onAnswer, onDone);
  return (
    <section ref={card} className="approval" aria-label={`Approval: ${title}`}>
      <div className="title">
        <Icon name="lock" />
        {title}
      </div>
      <dl>
        {facts.map((fact) => (
          <div key={fact.name} className="contents">
            <dt>{fact.name}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
        {quoted && (
          <div className="contents">
            <dt>{quoted.name}</dt>
            <dd>
              <blockquote className="quoted m-0">{quoted.text}</blockquote>
            </dd>
          </div>
        )}
      </dl>
      {warning && (
        <div className="warn" role="note">
          <Icon name="warn" />
          <span>{warning}</span>
        </div>
      )}
      <div className="grid gap-2">
        <div className="flex flex-wrap gap-2" data-answering={beat ? "" : undefined}>
          {answers.map((button) => (
            <Button
              key={button.id}
              action={button.action}
              data-chosen={beat && answer === button.id ? "" : undefined}
              onClick={() => {
                press(button.id);
              }}
            >
              {button.label}
            </Button>
          ))}
        </div>
        <p className="small muted">{foot}</p>
      </div>
    </section>
  );
}
