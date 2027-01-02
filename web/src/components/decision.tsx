import { type ReactNode, useId, useState } from "react";

import type { Action } from "@/components/actions";
import { AnswerButtons } from "@/components/answer-buttons";
import { Button, LinkButton } from "@/components/button";
import { Field } from "@/components/field";
import { Dot } from "@/components/surfaces";
import { Tick } from "@/components/tick";
import { useAnswer } from "@/components/use-answer";
import { colorIn, uncolor } from "@/pencil/moments";
import { useDrawn } from "@/pencil/use-marks";

export interface Choice {
  id: string;
  label: string;
  /** A time or an amount after the label, already formatted. */
  detail?: string | undefined;
  /** A line under its label. */
  line?: string | undefined;
  /** A note at its end: "Suggested". */
  note?: string | undefined;
  /** Its key, shown at its end on a computer: "1". */
  shortcut?: string | undefined;
}

export interface ButtonAnswer {
  id: string;
  label: string;
  /** What it does, which gives its icon. */
  action: Action;
  /** Its key, shown after its label on a computer: "y". */
  shortcut?: string | undefined;
  /** The page's next step: at most one. */
  primary?: boolean | undefined;
  /** It answers nothing: it opens something, such as "Change it", and the card stays. */
  onOpen?: (() => void) | undefined;
}

/** The templates: choose an option, confirm with a button, or fill in a value. */
export type Answers =
  | { kind: "choose"; options: Choice[]; across?: boolean }
  | { kind: "confirm"; buttons: ButtonAnswer[] }
  | {
      kind: "fill";
      label: string;
      value?: string;
      hint?: string;
      numeric?: boolean;
      date?: boolean;
    };

export interface DecideByProps {
  text: string;
  soon?: boolean | undefined;
  /** Beside it, Later: leave the question for later. */
  onLater?: (() => void) | undefined;
}

export interface DecisionProps {
  question: string;
  /** One line of why: text, or Jess's Markdown already made into elements. */
  why?: ReactNode;
  answers: Answers;
  /** The decide-by time, already written; `soon` when it is close: amber, "look now". */
  decideBy?: DecideByProps | undefined;
  /** A quiet answer under the others, for a question that needs none: "Leave it". */
  dismiss?: Pick<Choice, "id" | "label"> | undefined;
  /** What the tick allows from now on, in the API's exact words. */
  tick?: string | undefined;
  /** Runs on the press: the answer counts at once. A filled-in value is its text. `ticked`: whatever the answer. */
  onAnswer: (answer: string, ticked: boolean) => void;
  /** Runs once the beat has played: the next question takes this one's place. */
  onDone?: ((answer: string) => void) | undefined;
  /** In a list of cards: the answered card is ticked and folds away, rather than stepping out. */
  fold?: boolean | undefined;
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
  chosen?: boolean | undefined;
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
        {choice.line && (
          <>
            <br />
            <span className="small muted num">{choice.line}</span>
          </>
        )}
      </span>
      {choice.note && <span className="small muted">{choice.note}</span>}
      {choice.shortcut && <kbd>{choice.shortcut}</kbd>}
    </button>
  );
}

/** When it is needed, and Later. */
export function DecideBy({ text, soon, onLater }: DecideByProps) {
  return (
    <p className={soon ? "small flex items-center gap-2" : "small muted"}>
      {soon && <Dot status="soon" />}
      <span>{text}</span>
      {onLater && (
        <>
          {" "}
          <LinkButton onClick={onLater}>Later</LinkButton>
        </>
      )}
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
        if (value.trim()) onSave(value.trim());
      }}
    >
      <Field
        label={answers.label}
        hint={answers.hint}
        value={value}
        inputMode={answers.numeric ? "decimal" : undefined}
        type={answers.date ? "date" : "text"}
        required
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
function Choices({
  answers,
  answer,
  beat,
  onPress,
}: {
  answers: Extract<Answers, { kind: "choose" }>;
  answer: string | null;
  beat: boolean;
  onPress: (id: string) => void;
}) {
  return (
    <div className={answers.across ? "opts across" : "opts"} data-answering={beat ? "" : undefined}>
      {answers.options.map((choice) => (
        <Option
          key={choice.id}
          choice={choice}
          pressed={answer === choice.id}
          chosen={beat && answer === choice.id}
          onPress={() => {
            onPress(choice.id);
          }}
        />
      ))}
    </div>
  );
}

export function DecisionCard(props: DecisionProps) {
  const { question, why, answers, decideBy, dismiss, tick, onAnswer, onDone, fold } = props;
  const title = useId();
  const [ticked, setTicked] = useState(false);
  const { card, answer, beat, press } = useAnswer(
    (id: string) => {
      onAnswer(id, tick !== undefined && ticked);
    },
    onDone,
    fold,
  );
  const state = { answer, beat, onPress: press };
  return (
    <section ref={card} className="card decision" aria-labelledby={title}>
      <div>
        <h3 id={title}>{question}</h3>
        {typeof why === "string" ? <p className="muted">{why}</p> : why}
      </div>
      {answers.kind === "fill" && (
        <FillIn answers={answers} answered={answer !== null} chosen={beat} onSave={press} />
      )}
      {answers.kind === "choose" && <Choices answers={answers} {...state} />}
      {answers.kind === "confirm" && <AnswerButtons answers={answers.buttons} {...state} />}
      {tick && <Tick text={tick} ticked={ticked} onTick={setTicked} />}
      {decideBy && <DecideBy {...decideBy} />}
      {dismiss && (
        <p className="small">
          <LinkButton
            onClick={() => {
              press(dismiss.id);
            }}
          >
            {dismiss.label}
          </LinkButton>
        </p>
      )}
    </section>
  );
}
