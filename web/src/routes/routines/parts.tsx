// A routine's parts in their order, and the one being added or changed under them: on the page of one that is there, and
// of a new one.

import { useState } from "react";

import { Warning } from "@/components/surfaces";
import { AddPart, PickPart } from "./add-part";
import { isReview, type MadeRoutine, moved, type PartSpec, type PartView } from "./data";
import { brainPageOf, keyOf, type Known, nameOf, useKnownParts } from "./known-parts";
import { type ListedPart, PartList } from "./part-list";
import { SettingsForm } from "./settings-form";
import { inShort } from "./typed-part";
import type { ChangeParts, PartWriting } from "./use-writing";
import { refusal, type RoutineWrites } from "./writes";
import { WritingPart } from "./writing-part";

const MOST_PARTS = 20;
// The weekly review's own page does it: elsewhere it does nothing (jess/commands/reviews/routine.py)
const ONLY_IN_REVIEW = "built_in:review.plan";

/** One of a routine that is there says what of it is gone. */
type Held = PartSpec & Partial<Pick<PartView, "name" | "page_gone" | "part_gone">>;

function noteOf({ part, page_gone, part_gone }: Held, known: readonly Known[]): string {
  if (part.type === "built_in") return known.find(({ key }) => key === keyOf(part))?.about ?? "";
  if (part.type === "own") {
    const gone = page_gone ? ". The page it is kept on is gone: pick another" : "";
    return `Yours: "${inShort(part.words)}"${gone}`;
  }
  const kind = part.type === "script" ? "A script" : "A skill";
  return part_gone ? `${kind} that isn't in use` : kind;
}

function listed(held: Held, known: readonly Known[]): ListedPart {
  const { id, is_on: on = true, part } = held;
  const one = part.type === "own" ? null : known.find(({ key }) => key === keyOf(part));
  return {
    id: id ?? "",
    on,
    name: held.name ?? nameOf(part, known),
    note: noteOf(held, known),
    edits: part.type === "own" || Boolean(one?.fields.fields.length),
    page: held.part_gone ? null : brainPageOf(part),
  };
}

interface PartsProps {
  parts: readonly Held[];
  /** Throws the API's refusal. */
  changeParts: ChangeParts;
  writing: PartWriting;
  writes: RoutineWrites;
  /** The one they are of, when it is there. */
  routine?: MadeRoutine | undefined;
}

/** What is open under the parts. */
function Under({
  known,
  writing,
  writes,
  routine,
  full,
}: Pick<PartsProps, "writing" | "writes" | "routine"> & { known: Known[]; full: boolean }) {
  const now = writing.writing;
  if (now === null) return full ? null : <AddPart writing={writing} />;
  if (now.step === "own")
    return (
      <WritingPart
        typed={now.typed}
        onType={writing.typeOwn}
        unsaved={writing.unsaved}
        answered={routine?.answered ?? false}
        writes={writes}
        onSave={writing.saveOwn}
        onLeave={writing.leave}
      />
    );
  if (now.step === "settings")
    return (
      <SettingsForm
        name={now.name}
        fields={now.fields}
        typed={now.typed}
        onType={writing.typeSettings}
        unsaved={writing.unsaved}
        onSave={writing.saveSettings}
        onLeave={writing.leave}
      />
    );
  const offered = known.filter(
    ({ key }) => key !== ONLY_IN_REVIEW || (routine !== undefined && isReview(routine)),
  );
  return <PickPart key={now.step} step={now.step} known={offered} writing={writing} />;
}

export function Parts({ parts, changeParts, writing, writes, routine }: PartsProps) {
  const known = useKnownParts();
  const [refused, setRefused] = useState("");
  const press = (how: Parameters<ChangeParts>[0]) => {
    setRefused("");
    changeParts(how)?.catch((error: unknown) => {
      setRefused(refusal(error));
    });
  };
  // Another one being written is saved or left first
  const free = writing.writing === null;
  return (
    <>
      <PartList
        parts={parts.map((part) => listed(part, known))}
        onMove={(moving, by) => {
          press((now) => {
            const from = now.findIndex((part) => part.id === moving);
            const to = from + by;
            return from < 0 || to < 0 || to >= now.length ? now : moved(now, from, by);
          });
        }}
        onEdit={
          free
            ? (id) => {
                writing.edit(id, known);
              }
            : undefined
        }
        onRemove={
          free
            ? (id) => {
                press((now) => now.filter((part) => part.id !== id));
              }
            : undefined
        }
        onTurn={(turning, on) => {
          press((now) => now.map((part) => (part.id === turning ? { ...part, is_on: on } : part)));
        }}
      />
      {refused && <Warning>{refused}</Warning>}
      <Under {...{ known, writing, writes, routine, full: parts.length >= MOST_PARTS }} />
    </>
  );
}
