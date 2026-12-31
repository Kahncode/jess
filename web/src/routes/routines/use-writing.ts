// The part being added or changed: one picked from those there are, with what it is given, or one in your words. The
// page holds what is typed, and asks before losing it.

import { useState } from "react";

import type { Part, PartSpec } from "./data";
import { keyOf, type Known, type SetPart, withSettings } from "./known-parts";
import { isChanged, NEW_PART, type TypedPart, typedPart } from "./typed-part";
import { type Setting, settingsFrom, type TypedSettings, typedSettings } from "./typed-settings";

/** `id`: of a part that is there already; null for a new one. */
export type Writing =
  | { step: "built_in" | "library" }
  | { step: "own"; id: string | null; from: TypedPart; typed: TypedPart }
  | {
      step: "settings";
      id: string | null;
      name: string;
      part: SetPart;
      fields: Setting[];
      from: TypedSettings;
      typed: TypedSettings;
    };

export type ChangeParts = (how: (parts: PartSpec[]) => PartSpec[]) => Promise<unknown> | undefined;

function isUnsaved(writing: Writing | null): boolean {
  if (writing?.step === "own") return isChanged(writing.typed, writing.from);
  if (writing?.step !== "settings") return false;
  return JSON.stringify(writing.typed) !== JSON.stringify(writing.from);
}

function settingsStep(id: string | null, { name, fields }: Known, part: SetPart): Writing {
  const from = typedSettings(fields.fields, part.settings);
  return { step: "settings", id, name, part, fields: fields.fields, from, typed: from };
}

/** `onWriting`: whether one is being written, which nothing may take away. */
export function useWriting(
  parts: readonly PartSpec[],
  changeParts: ChangeParts,
  onWriting?: (on: boolean) => void,
) {
  const [writing, setWriting] = useState<Writing | null>(null);
  // Once one was written, the focus goes on from the buttons under the parts
  const [wrote, setWrote] = useState(false);
  const write = (next: Writing | null) => {
    setWriting(next);
    setWrote(true);
    onWriting?.(next !== null);
  };
  const put = async (id: string | null, part: Part) => {
    const sent = changeParts((now) =>
      id === null || !now.some((each) => each.id === id)
        ? [...now, { is_on: true, part }]
        : now.map((each) => (each.id === id ? { ...each, part } : each)),
    );
    // Of a routine not added yet, it is there at once
    if (sent) await sent;
    write(null);
  };
  return {
    writing,
    wrote,
    unsaved: isUnsaved(writing),
    choose: (step: "built_in" | "library") => {
      write({ step });
    },
    inYourWords: () => {
      write({ step: "own", id: null, from: NEW_PART, typed: NEW_PART });
    },
    /** One of those there are: added at once when it is given nothing. */
    pick: async (one: Known) => {
      if (one.fields.fields.length) write(settingsStep(null, one, one.part));
      else await put(null, one.part);
    },
    edit: (id: string, known: readonly Known[]) => {
      const part = parts.find((each) => each.id === id)?.part;
      if (!part) return;
      if (part.type === "own") {
        const from = typedPart(part);
        write({ step: "own", id, from, typed: from });
        return;
      }
      const one = known.find(({ key }) => key === keyOf(part));
      if (one) write(settingsStep(id, one, part));
    },
    typeOwn: (typed: TypedPart) => {
      setWriting((now) => (now?.step === "own" ? { ...now, typed } : now));
    },
    typeSettings: (typed: TypedSettings) => {
      setWriting((now) => (now?.step === "settings" ? { ...now, typed } : now));
    },
    leave: () => {
      write(null);
    },
    saveOwn: async (part: Part) => {
      if (writing?.step === "own") await put(writing.id, part);
    },
    saveSettings: async () => {
      if (writing?.step !== "settings") return;
      const { id, part, fields, typed } = writing;
      await put(id, withSettings(part, settingsFrom(fields, typed, part.settings)));
    },
  };
}

export type PartWriting = ReturnType<typeof useWriting>;
