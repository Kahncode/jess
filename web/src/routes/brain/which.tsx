// "Which is right?" (jess-brain-2-skills.js): two facts of the page that contradict each other, at its top, one question
// at a time. Your answer is something you said; Leave it changes nothing, and the same two never ask again.

import { useState } from "react";

import { DecisionCard } from "@/components/decision";
import { Warning } from "@/components/surfaces";
import { plainLine } from "@/lib/markdown";
import { useFormat } from "@/shell/format";
import type { Conflict, Page } from "./data";
import { useDeciding } from "./use-deciding";
import { howKnown } from "./words";

const BOTH = "both";
const LEAVE = "leave";

function rightOf({ facts }: Conflict, answer: string): string[] {
  if (answer === LEAVE) return [];
  return facts.filter((_, i) => answer === BOTH || answer === String(i)).map(({ text }) => text);
}

export function WhichIsRight({ page }: { page: Page }) {
  const format = useFormat();
  const { refused, send, writes } = useDeciding();
  // The one just answered stays until its card has stepped out
  const [answered, setAnswered] = useState<Conflict | null>(null);
  // One refused is asked again, as a new card
  const [tries, setTries] = useState(0);
  const conflict = answered ?? page.conflicts[0];
  return (
    <>
      {refused && <Warning>{refused}</Warning>}
      {conflict && (
        <DecisionCard
          key={`${conflict.id} ${String(tries)}`}
          question="Which is right?"
          why="Two lines on this page say different things."
          answers={{
            kind: "choose",
            options: [
              ...conflict.facts.map((fact, i) => ({
                id: String(i),
                label: plainLine(fact.text),
                line: howKnown(format, fact),
              })),
              { id: BOTH, label: "Both" },
            ],
          }}
          dismiss={{ id: LEAVE, label: "Leave it" }}
          onAnswer={(answer) => {
            setAnswered(conflict);
            void send(writes.choose(conflict.id, rightOf(conflict, answer))).then((done) => {
              if (done) return;
              setAnswered(null);
              setTries((before) => before + 1);
            });
          }}
          onDone={() => {
            setAnswered(null);
          }}
        />
      )}
    </>
  );
}
