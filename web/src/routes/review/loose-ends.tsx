// The loose ends, in the weekly review (daily-7-review.js): projects with no next step, and what you never get to, each
// a question. What you answered stays, with what you said.

import { useEffect, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import { DecisionCard } from "@/components/decision";
import { Icon } from "@/components/icon";
import { Warning } from "@/components/surfaces";
import { useFormat } from "@/shell/format";
import type { LooseEnd, Review, ReviewWrites } from "./data";
import { PartHead } from "./part-head";
import {
  answerWord,
  askedBy,
  numberOf,
  questionOf,
  saidTo,
  takesMore,
  typedLabel,
  whyAsked,
} from "./words";

type Said = LooseEnd["answers"][number];
// Never what someone types: a title has no space at its end
const BACK = "back ";

/** Its answer, or the step or the number it asks for then, sent as it is pressed. */
function useAnswering(asked: LooseEnd, writes: ReviewWrites) {
  // The answer that waits for its step or its number
  const [adding, setAdding] = useState<Extract<Said, "step" | "first_step" | "said"> | null>(null);
  // An answered card plays its beat before what you said takes its place
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [turn, setTurn] = useState(0);
  const send = (answer: Said, typed?: string) => {
    const value = answer === "said" ? numberOf(typed ?? "") : null;
    if (Number.isNaN(value)) {
      setFailed("That isn't a number.");
      setTurn((now) => now + 1);
      return;
    }
    setFailed(null);
    setPlaying(true);
    const more = value === null ? typed && { step: typed } : { value };
    writes.answer(asked.id, { answer, ...more }).catch((error: unknown) => {
      const already = error instanceof ApiError && error.code === "answered_already";
      setFailed(already ? "You answered this already." : "That didn't go through. Try again.");
      setPlaying(false);
      setTurn((now) => now + 1);
    });
  };
  return {
    adding,
    playing,
    failed,
    turn,
    onAnswer: (pressed: string) => {
      if (adding && pressed !== BACK) send(adding, pressed);
      else if (!adding && !takesMore(pressed)) send(pressed as Said);
    },
    onDone: (pressed: string) => {
      setPlaying(false);
      setAdding(!adding && takesMore(pressed) ? pressed : null);
    },
  };
}

function Answered({ asked, focus }: { asked: LooseEnd; focus: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focus && document.activeElement === document.body) box.current?.focus();
  }, [focus]);
  return (
    <div
      ref={box}
      className="review-said"
      tabIndex={-1}
      role="group"
      aria-label={questionOf(asked)}
    >
      <Icon name="check" />
      <span className="text">
        <span>{questionOf(asked)}</span>
        <span className="small muted">{saidTo(asked)}</span>
      </span>
    </div>
  );
}

function Question({ asked, writes }: { asked: LooseEnd; writes: ReviewWrites }) {
  const format = useFormat();
  const [wasOpen] = useState(asked.answer === null);
  const { adding, playing, failed, turn, ...on } = useAnswering(asked, writes);
  if (asked.answer && !playing) return <Answered asked={asked} focus={wasOpen} />;
  const by = askedBy(format, asked);
  return (
    <div className="grid gap-2">
      <DecisionCard
        key={`${adding ?? ""} ${String(turn)}`}
        question={questionOf(asked)}
        why={
          adding && adding !== "said"
            ? "It goes in it, and I suggest it for next week."
            : whyAsked(format, asked)
        }
        answers={
          adding
            ? { kind: "fill", label: typedLabel(adding), numeric: adding === "said" }
            : {
                kind: "choose",
                options: asked.answers.map((said) => ({ id: said, label: answerWord(said) })),
              }
        }
        dismiss={adding ? { id: BACK, label: "Another answer" } : undefined}
        decideBy={by && !adding ? { text: by } : undefined}
        {...on}
      />
      {failed && <Warning>{failed}</Warning>}
    </div>
  );
}

export function LooseEnds({ review, writes }: { review: Review; writes: ReviewWrites }) {
  const count = (...abouts: LooseEnd["about"][]) =>
    review.loose_ends.filter(({ about }) => abouts.includes(about)).length;
  const [steps, never] = [count("no_step"), count("never", "in_the_way")];
  const numbers = count("number");
  const said = [
    steps && `${steps === 1 ? "one project" : `${String(steps)} projects`} without a next step`,
    never && `${never === 1 ? "one thing" : `${String(never)} things`} you never get to`,
    numbers && `${numbers === 1 ? "one number" : `${String(numbers)} numbers`} only you know`,
  ]
    .filter(Boolean)
    .join(", and ");
  return (
    <>
      <PartHead title="Loose ends">{`${said.charAt(0).toUpperCase()}${said.slice(1)}.`}</PartHead>
      {review.loose_ends.map((asked) => (
        <Question key={asked.id} asked={asked} writes={writes} />
      ))}
    </>
  );
}
