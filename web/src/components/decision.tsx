import { type ReactNode, useId, useState } from "react";

import type { Action } from "@/components/actions";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Dot } from "@/components/surfaces";
import { useAnswer } from "@/components/use-answer";
import { colorIn, uncolor } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

export interface Choice {
  id: string;
  label: string;
  /** A time or an amount after the label, already formatted. */
  detail?: string;
  /** A note at its end: "Suggested". */
  note?: string;
}

export interface ButtonAnswer {
  id: string;
  label: string;
  action: Action;
}

/** The templates: choose an option, confirm with a button, or fill in a value. */
export type Answers =
  | { kind: "choose"; options: Choice[]; across?: boolean }
  | { kind: "confirm"; buttons: ButtonAnswer[] }
  | { kind: "fill"; label: string; value?: string; hint?: string; numeric?: boolean };

export interface DecisionProps {
  question: string;
  why: string;
  answers: Answers;
  /** The decide-by time, already written; `soon` when it is close: amber, "look now". */
  decideBy?: { text: string; soon?: boolean };
  /** Runs on the press: the answer counts at once. A filled-in value is its text. */
  onAnswer: (answer: string) => void;
  /** Runs once the beat has played: the next question takes this one's place. */
  onDone?: (answer: string) => void;
  /** In a list of cards: the answered card is ticked and folds away, rather than stepping out. */
  fold?: boolean;
}

/** An option: a choice, colored in when chosen. */
export function Option({
  choice,
  pressed,
  chosen,
  onPress,
}: {
  choice: Choice;
  pressed: boolean;
  chosen?: boolean;
  onPress: () => void;
}) {
  const { ref } = useDrawn<HTMLButtonElement, boolean>(pressed, (marks, option, was) => {
    if (pressed) colorIn(marks, option);
    else if (was) uncolor(marks, option);
  });
  return (
    <button
      ref={ref}
      type="button"
      className="opt"
      aria-pressed={pressed}
      data-chosen={chosen ? "" : undefined}
      onClick={onPress}
    >
      <i aria-hidden="true" />
      <span>
        {choice.label}
        {choice.detail && <span className="num"> {choice.detail}</span>}
      </span>
      {choice.note && <span className="small muted">{choice.note}</span>}
    </button>
  );
}

function DecideBy({ text, soon }: { text: string; soon?: boolean | undefined }) {
  return (
    <p className={soon ? "small flex items-center gap-2" : "small muted"}>
      {soon && <Dot status="soon" />}
      <span>{text}</span>
    </p>
  );
}

function FillIn({
  answers,
  answered,
  chosen,
  onSave,
}: {
  answers: Extract<Answers, { kind: "fill" }>;
  answered: boolean;
  chosen: boolean;
  onSave: (value: string) => void;
}) {
  const [value, setValue] = useState(answers.value ?? "");
  return (
    <form
      className="grid gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(value);
      }}
    >
      <Field
        label={answers.label}
        hint={answers.hint}
        value={value}
        inputMode={answers.numeric ? "numeric" : undefined}
        onChange={(event) => {
          setValue(event.target.value);
        }}
      />
      <div className="flex" data-answering={chosen ? "" : undefined}>
        <Button
          type="submit"
          action="confirm"
          disabled={answered && !chosen}
          data-chosen={chosen ? "" : undefined}
        >
          Save
        </Button>
      </div>
    </form>
  );
}

/** A decision card: the question, one line of why, the answers, the decide-by time. One press is the answer. */
export function DecisionCard({
  question,
  why,
  answers,
  decideBy,
  onAnswer,
  onDone,
}: DecisionProps) {
  const title = useId();
  const { card, answer, beat, press } = useAnswer(onAnswer, onDone);
  let body: ReactNode;
  if (answers.kind === "fill") {
    body = <FillIn answers={answers} answered={answer !== null} chosen={beat} onSave={press} />;
  } else if (answers.kind === "choose") {
    body = (
      <div
        className={answers.across ? "opts across" : "opts"}
        data-answering={beat ? "" : undefined}
      >
        {answers.options.map((choice) => (
          <Option
            key={choice.id}
            choice={choice}
            pressed={answer === choice.id}
            chosen={beat && answer === choice.id}
            onPress={() => {
              press(choice.id);
            }}
          />
        ))}
      </div>
    );
  } else {
    body = (
      <div className="flex flex-wrap gap-2" data-answering={beat ? "" : undefined}>
        {answers.buttons.map((button) => (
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
    );
  }
  return (
    <section ref={card} className="card decision" aria-labelledby={title}>
      <div>
        <h3 id={title}>{question}</h3>
        <p className="muted">{why}</p>
      </div>
      {body}
      {decideBy && <DecideBy text={decideBy.text} soon={decideBy.soon} />}
    </section>
  );
}
