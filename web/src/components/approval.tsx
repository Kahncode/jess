import { type ReactNode, useState } from "react";

import { AnswerButtons } from "@/components/answer-buttons";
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
  quoted?: { name: string; text: string } | undefined;
  /** What code found to look at first, such as notes from one client going to another. */
  warning?: ReactNode | undefined;
  /** What the tick allows from now on, in the API's exact words. Never shown beside a warning. */
  tick?: string | undefined;
  answers: ButtonAnswer[];
  /** When it expires and what no answer means, already written. */
  foot: string;
  /** `ticked`: the tick was set, whatever the answer. */
  onAnswer: (answer: string, ticked: boolean) => void;
  onDone?: ((answer: string) => void) | undefined;
  /**
   * Whether a press counts now. A card that has just taken the place of an answered one says no for a moment, so a
   * second tap meant for the question before can't approve it.
   */
  armed?: (() => boolean) | undefined;
}

function Facts({ facts, quoted }: Pick<ApprovalProps, "facts" | "quoted">) {
  return (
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
  );
}

/** "Don't ask again", unticked on every new card. No key sets it: only a press, or the space bar on it. */
function Tick({
  text,
  ticked,
  onTick,
}: {
  text: string;
  ticked: boolean;
  onTick: (ticked: boolean) => void;
}) {
  return (
    <label className="allow">
      <input
        type="checkbox"
        checked={ticked}
        onChange={(event) => {
          onTick(event.target.checked);
        }}
      />
      {text}
    </label>
  );
}

/**
 * An approval: the ink frame with its title bar, the facts as a list, then plain buttons. One press, no pencil, no
 * bounce. The frame is reserved (D44): only this component may use the `approval` class, for cards that code builds
 * from a real action (web/tests/rules.test.ts). It renders no model text and no outside content but the quoted one.
 */
export function ApprovalCard(props: ApprovalProps) {
  const { title, facts, quoted, warning, tick, answers, foot, onAnswer, onDone, armed } = props;
  const [ticked, setTicked] = useState(false);
  const offered = warning ? undefined : tick;
  const { card, answer, beat, press } = useAnswer((id: string) => {
    onAnswer(id, offered !== undefined && ticked);
  }, onDone);
  const pressArmed = (id: string) => {
    if (armed?.() !== false) press(id);
  };
  return (
    <section ref={card} className="approval" aria-label={`Approval: ${title}`}>
      <div className="title">
        <Icon name="lock" />
        {title}
      </div>
      <Facts facts={facts} quoted={quoted} />
      {warning && (
        <div className="warn" role="note">
          <Icon name="warn" />
          <span>{warning}</span>
        </div>
      )}
      <div className="grid gap-2">
        {offered && <Tick text={offered} ticked={ticked} onTick={setTicked} />}
        <AnswerButtons answers={answers} answer={answer} beat={beat} onPress={pressArmed} />
        <p className="small muted">{foot}</p>
      </div>
    </section>
  );
}
