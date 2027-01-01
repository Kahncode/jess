// The questions of a part, over what they change: an answer updates the card in place.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "@/api/client";
import { DecisionCard } from "@/components/decision";
import { useSay, useWrite } from "@/shell/undo-context";
import { importPartQuery, type PartDetail, type PartQuestion } from "./data";

function Question({
  question,
  keys,
  onAnswer,
  onDone,
}: {
  question: PartQuestion;
  /** The keys of its answers, on the first question alone. */
  keys: (string | undefined)[];
  onAnswer: (option: number) => void;
  onDone: () => void;
}) {
  return (
    <DecisionCard
      question={question.title}
      answers={{
        kind: "choose",
        options: question.options.map((label, i) => ({
          id: String(i),
          label,
          // The first is what the card proposes already
          note: i ? undefined : "Suggested",
          shortcut: keys[i],
        })),
      }}
      decideBy={{ text: "For this part only" }}
      onAnswer={(option) => {
        onAnswer(Number(option));
      }}
      onDone={onDone}
    />
  );
}

export function PartQuestions({ part, keys }: { part: PartDetail; keys: (string | undefined)[] }) {
  const client = useQueryClient();
  const write = useWrite();
  const say = useSay();
  // Each keeps its place until it has stepped out
  const [leaving, setLeaving] = useState<ReadonlySet<string>>(new Set());
  // One whose answer couldn't be saved is asked afresh
  const [asked, setAsked] = useState(0);
  const shown = part.questions.filter(({ id, answer }) => answer === null || leaving.has(id));
  const stays = (id: string, on: boolean) => {
    setLeaving((was) => {
      const next = new Set(was);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  };
  const answer = async (id: string, option: number) => {
    const params = { path: { question_id: id } };
    try {
      const { value } = await write((init) =>
        api.POST("/api/imports/questions/{question_id}/answer", {
          params,
          body: { option },
          ...init,
        }),
      );
      client.setQueryData(importPartQuery(part.id).queryKey, value);
    } catch {
      say("I couldn't save your answer. Try again.");
      setAsked((times) => times + 1);
      void client.invalidateQueries({ queryKey: importPartQuery(part.id).queryKey });
    }
  };
  return shown.map((question, i) => (
    <Question
      key={`${question.id}:${String(asked)}`}
      question={question}
      keys={i ? [] : keys}
      onAnswer={(option) => {
        stays(question.id, true);
        void answer(question.id, option);
      }}
      onDone={() => {
        stays(question.id, false);
      }}
    />
  ));
}
