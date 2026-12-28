// What a ritual's page has of its own in Automations (jess-automations.js, "A ritual" and "Writing a part"): when it
// runs, its parts, one of yours being written, and on the weekly review what you never get to.

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/button";
import { Warning } from "@/components/surfaces";
import { AskBeforeLeaving } from "@/shell/ask-before-leaving";
import {
  builtInQuery,
  isEmpty,
  isReview,
  moved,
  type PartSpec,
  type PartView,
  type Ritual,
} from "./data";
import { NeverGotTo } from "./never";
import { type ListedPart, PartList } from "./part-list";
import { inShort, isChanged, NEW_PART, type TypedPart, typedPart } from "./typed-part";
import { WhenCard } from "./when";
import { refusal, type RitualWrites } from "./writes";
import { WritingPart } from "./writing-part";

const MOST_PARTS = 20;

function useListed(parts: readonly PartView[]): ListedPart[] {
  const { data: builtIn = [] } = useQuery(builtInQuery);
  return parts.map(({ id, name, is_on: on, part, page_gone }) => {
    if (part.type === "built_in") {
      const note = builtIn.find(({ kind }) => kind === part.kind)?.about ?? "";
      return { id, name, on, own: false, note };
    }
    const gone = page_gone ? ". The page it is kept on is gone: pick another" : "";
    return { id, name, on, own: true, note: `Yours: "${inShort(part.words)}"${gone}` };
  });
}

/** The part being written: a new one with no id, and as it was before. */
interface Writing {
  id: string | null;
  from: TypedPart;
  typed: TypedPart;
}

export function RitualParts({
  ritual,
  writes,
  onWriting,
}: {
  ritual: Ritual;
  writes: RitualWrites;
  /** Whether a part is being written, which nothing may take away. */
  onWriting: (on: boolean) => void;
}) {
  const [writing, setWriting] = useState<Writing | null>(null);
  const [refused, setRefused] = useState("");
  const listed = useListed(ritual.parts);
  // Once one was written, the focus goes on from the button under the parts
  const [wrote, setWrote] = useState(false);
  const write = (next: Writing | null) => {
    setWriting(next);
    setWrote(true);
    onWriting(next !== null);
  };
  const changeParts = (how: (parts: PartSpec[]) => PartSpec[]) =>
    writes.change(ritual.id, (now) => ({ ...now, parts: how(now.parts) }));
  const press = (how: (parts: PartSpec[]) => PartSpec[]) => {
    setRefused("");
    changeParts(how).catch((error: unknown) => {
      setRefused(refusal(error));
    });
  };
  const edit = (id: string) => {
    const part = ritual.parts.find((each) => each.id === id)?.part;
    if (part?.type !== "own") return;
    const from = typedPart(part);
    write({ id, from, typed: from });
  };
  const unsaved = writing !== null && isChanged(writing.typed, writing.from);
  const id = writing?.id ?? null;
  return (
    <>
      {!writing && <WhenCard ritual={ritual} writes={writes} />}
      <section className="sec">
        <div>
          <h2>What is in it</h2>
          <p className="muted">
            In this order. Turn off what you don&apos;t want, and add your own.
          </p>
        </div>
        {isEmpty(ritual) && (
          <p role="status">
            {ritual.parts.length ? "Every part is off" : "It has no part yet"}, so it doesn&apos;t
            run. {ritual.parts.length ? "Turn one on, and it runs again." : "Add one first."}
          </p>
        )}
        <PartList
          parts={listed}
          onMove={(moving, by) => {
            press((parts) => {
              const from = parts.findIndex((part) => part.id === moving);
              const to = from + by;
              return from < 0 || to < 0 || to >= parts.length ? parts : moved(parts, from, by);
            });
          }}
          // Another one being written is saved or left first
          onEdit={writing ? undefined : edit}
          onTurn={(turning, on) => {
            press((parts) =>
              parts.map((part) => (part.id === turning ? { ...part, is_on: on } : part)),
            );
          }}
        />
        {refused && <Warning>{refused}</Warning>}
        {writing ? (
          <WritingPart
            typed={writing.typed}
            onType={(typed) => {
              setWriting({ ...writing, typed });
            }}
            unsaved={unsaved}
            answered={ritual.answered}
            writes={writes}
            onSave={async (part) => {
              await changeParts((parts) =>
                id === null || !parts.some((each) => each.id === id)
                  ? [...parts, { is_on: true, part }]
                  : parts.map((each) => (each.id === id ? { ...each, part } : each)),
              );
              write(null);
            }}
            onLeave={() => {
              write(null);
            }}
            onRemove={
              id === null
                ? undefined
                : async () => {
                    await changeParts((parts) => parts.filter((each) => each.id !== id));
                    write(null);
                  }
            }
          />
        ) : (
          ritual.parts.length < MOST_PARTS && (
            <div>
              <Button
                action="add"
                autoFocus={wrote}
                onClick={() => {
                  write({ id: null, from: NEW_PART, typed: NEW_PART });
                }}
              >
                Add a part
              </Button>
            </div>
          )
        )}
      </section>
      {!writing && isReview(ritual) && <NeverGotTo writes={writes} />}
      <AskBeforeLeaving unsaved={unsaved} />
    </>
  );
}
