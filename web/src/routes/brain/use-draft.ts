// What you typed in a page, kept on this device until it is saved or left, as the notes of a task are: a reload or a
// refused save never loses it.

import { useState } from "react";

import { type Draft, forgetDraft, keepDraft, readDraft } from "@/routes/projects/page/drafts";
import type { Page } from "./data";
import { splitHeader } from "./text";

export function usePageDraft(path: string) {
  const key = `brain:${path}`;
  const [value, setValue] = useState<Draft | null>(() => readDraft(key));
  const set = (next: Draft | null) => {
    setValue(next);
    if (next) keepDraft(key, next);
    else forgetDraft(key);
  };
  return {
    value,
    set,
    /** The page's text as it is, without its header. */
    start: ({ text, version }: Page) => {
      set({ body: splitHeader(text).body, base: version });
    },
  };
}

export type PageDraft = ReturnType<typeof usePageDraft>;
