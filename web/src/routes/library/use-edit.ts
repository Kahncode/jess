// What you type in a skill or a script, kept on this device until it is saved or left, as a page of the Brain is: a
// reload or a refused save never loses it.

import { useState } from "react";

import { type Draft, forgetDraft, keepDraft, readDraft } from "@/routes/projects/page/drafts";

export interface Edit<Text> {
  text: Text;
  /** The version it started from. */
  base: string;
  /** Refused: the page changed since `base`. */
  conflict?: boolean | undefined;
}

function read<Text extends object>(kept: Draft | null, empty: Text): Edit<Text> | null {
  if (!kept) return null;
  try {
    const text = JSON.parse(kept.body) as Partial<Text>;
    return { text: { ...empty, ...text }, base: kept.base ?? "", conflict: kept.conflict };
  } catch {
    return null;
  }
}

/** `key`: what is edited, "skill:write-a-quote". `empty`: every field of its text. */
export function useEdit<Text extends object>(key: string, empty: Text) {
  const place = `library:${key}`;
  const [value, setValue] = useState(() => read(readDraft(place), empty));
  const set = (next: Edit<Text> | null) => {
    setValue(next);
    if (next)
      keepDraft(place, {
        body: JSON.stringify(next.text),
        base: next.base,
        conflict: next.conflict,
      });
    else forgetDraft(place);
  };
  return { value, set };
}
