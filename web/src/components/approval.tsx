import { Fragment, type ReactNode, useState } from "react";

import { AnswerButtons } from "@/components/answer-buttons";
import type { ButtonAnswer } from "@/components/decision";
import { Icon } from "@/components/icon";
import { useAnswer } from "@/components/use-answer";

export interface ApprovalFact {
  name: string;
  /** From the real action, never from a model: the address it goes to, the account it goes from. */
  value: string;
  /** Code's own words under it: "You've never written to this address." */
  note?: string | null | undefined;
}

/** Someone may be trying to trick you (D133): what is wrong, the addresses one above the other, and why it matters. */
export interface LargeWarning {
  wrong: string;
  /** Each address in its pieces, as written; `differs`: what to look at in it. */
  compare: { label: string; value: { text: string; differs: boolean }[] }[];
  why: string;
}

export interface ApprovalProps {
  /** What the action is: "Send this email". */
  title: string;
  facts: ApprovalFact[];
  /** The content being approved, such as an email's text: quoted on sunken paper, inside the frame. */
  quoted?: { name: string; text: string } | undefined;
  /** What code found to look at first, such as notes from one client going to another. */
  warning?: ReactNode | undefined;
  /** Takes the title bar: the action's own title moves under it. */
  largeWarning?: LargeWarning | undefined;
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
      {facts.map((fact, i) => (
        <div key={`${fact.name}:${String(i)}`} className="contents">
          <dt>{fact.name}</dt>
          <dd>
            {fact.value}
            {fact.note && <p className="small muted">{fact.note}</p>}
          </dd>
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

type Pieces = LargeWarning["compare"][number]["value"];

/** An address with what to look at marked. A screen reader hears it whole, then what is marked. */
function Address({ pieces }: { pieces: Pieces }) {
  const whole = pieces.map(({ text }) => text).join("");
  const marked = pieces.filter(({ differs }) => differs).map(({ text }) => text);
  return (
    <>
      <span className="sr-only select-none">
        {marked.length ? `${whole}, look at: ${marked.join(", ")}` : whole}
      </span>
      <span aria-hidden="true">
        {pieces.map(({ text, differs }, i) => (
          <Fragment key={i}>
            {differs ? <mark>{text}</mark> : text}
            {text.endsWith("@") && <wbr />}
          </Fragment>
        ))}
      </span>
    </>
  );
}

/** The top of a card with a large warning: what is wrong, the evidence, then what the action is. */
function Warned({ title, wrong, compare, why }: { title: string } & LargeWarning) {
  return (
    <>
      <div className="title">
        <Icon name="warn" />
        <h3>{wrong}</h3>
      </div>
      <div className="compare">
        <dl>
          {compare.map(({ label, value }) => (
            <Fragment key={label}>
              <dt>{label}</dt>
              <dd>
                <Address pieces={value} />
              </dd>
            </Fragment>
          ))}
        </dl>
        <p>{why}</p>
      </div>
      <p className="action">
        <Icon name="lock" />
        <b>{title}</b>
      </p>
    </>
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
  const { title, facts, quoted, warning, largeWarning, tick, answers, foot } = props;
  const { onAnswer, onDone, armed } = props;
  const [ticked, setTicked] = useState(false);
  const offered = warning || largeWarning ? undefined : tick;
  const { card, answer, beat, press } = useAnswer((id: string) => {
    onAnswer(id, offered !== undefined && ticked);
  }, onDone);
  const pressArmed = (id: string) => {
    if (armed?.() !== false) press(id);
  };
  return (
    <section
      ref={card}
      className={largeWarning ? "approval loud" : "approval"}
      aria-label={`Approval: ${largeWarning ? `${largeWarning.wrong}. ${title}` : title}`}
    >
      {largeWarning ? (
        <Warned title={title} {...largeWarning} />
      ) : (
        <div className="title">
          <Icon name="lock" />
          {title}
        </div>
      )}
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
