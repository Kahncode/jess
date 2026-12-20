import { useState } from "react";

import { Button } from "@/components/button";
import { type Choice, Option } from "@/components/decision";

export interface Captured {
  id: string;
  name: string;
  /** What it became: "Task · 10 min", "Added to Home repairs". */
  became: string;
}

export interface CaptureReviewProps {
  title: string;
  found: Captured[];
  /** What Jess couldn't tell, as one question. */
  question?: { text: string; options: Choice[] } | undefined;
  onChange: (id: string) => void;
  onAnswer: (id: string) => void;
}

/** Capture review: one card per dump, what each thing became, and the one question left. */
export function CaptureReview({ title, found, question, onChange, onAnswer }: CaptureReviewProps) {
  const [chosen, setChosen] = useState<string | null>(null);
  return (
    <section className="card capture" aria-label={title}>
      <h3>{title}</h3>
      <div role="list">
        {found.map((thing) => (
          <div
            key={thing.id}
            role="listitem"
            className="flex items-center gap-2 border-b border-line py-2"
          >
            <span className="min-w-0 flex-1">
              {thing.name}
              <br />
              <span className="small muted">{thing.became}</span>
            </span>
            <Button
              action="edit"
              small
              aria-label={`Change ${thing.name}`}
              onClick={() => {
                onChange(thing.id);
              }}
            >
              Change
            </Button>
          </div>
        ))}
      </div>
      {question && (
        <>
          <p>{question.text}</p>
          <div className="opts across" role="group" aria-label={question.text}>
            {question.options.map((choice) => (
              <Option
                key={choice.id}
                choice={choice}
                pressed={chosen === choice.id}
                onPress={() => {
                  setChosen(choice.id);
                  onAnswer(choice.id);
                }}
              />
            ))}
          </div>
        </>
      )}
    </section>
  );
}
