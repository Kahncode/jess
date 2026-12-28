// What you typed in the parts of How you write, until it is saved. A part is saved from the version you typed over: when
// it was saved elsewhere since, or removed, you choose, and nothing you typed is lost.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { overText, type Part, type Writing, writingQuery } from "./data";
import type { PartWrites } from "./writes";

export const REFUSED = {
  too_long: "It is too long, so nothing was saved.",
  name_taken: "There is a part with this name already.",
  too_many: "There are too many parts. Remove one first.",
  writing_unreadable:
    "The page's file was edited by hand and I can't read it, so nothing was saved.",
  writing_unavailable: "I can't write the page's file now, so nothing was saved.",
};

export interface Draft {
  /** The part as it was when you began to type. */
  part: Part;
  text: string;
  /** The part as it was saved since, when it was. */
  since?: Part;
  refused?: string;
}

type Drafts = Readonly<Record<string, Draft>>;

const without = (drafts: Drafts, id: string): Drafts =>
  Object.fromEntries(Object.entries(drafts).filter(([key]) => key !== id));

export function useDrafts(writing: Writing, writes: PartWrites) {
  const queryClient = useQueryClient();
  const [drafts, setDrafts] = useState<Drafts>({});
  const [saving, setSaving] = useState(false);
  const drop = (id: string) => {
    setDrafts((was) => without(was, id));
  };
  const isGone = (id: string) => !writing.parts.some((part) => part.id === id);
  const send = async (draft: Draft, write: () => Promise<Writing>) => {
    const { id } = draft.part;
    try {
      const { parts } = await write();
      const saved = parts.find((part) => part.id === id);
      setDrafts((was) => {
        const now = was[id];
        // Typed on while it was saved
        if (saved && now && now.text !== draft.text)
          return { ...was, [id]: { part: saved, text: now.text } };
        return without(was, id);
      });
    } catch (error) {
      const now: Omit<Draft, "text"> = { part: draft.part };
      if (error instanceof ApiError && error.code === "part_changed")
        now.since = (error.body as { current: Part }).current;
      else if (error instanceof ApiError && error.code === "part_not_found")
        await queryClient.invalidateQueries({ queryKey: writingQuery.queryKey });
      else now.refused = refusalText(error, REFUSED);
      setDrafts((was) => ({ ...was, [id]: { ...now, text: was[id]?.text ?? draft.text } }));
    }
  };
  const open = Object.values(drafts);
  const waits = open.filter(({ part, since }) => !since && !isGone(part.id));
  return {
    drafts,
    /** Those typed in whose part was removed elsewhere. */
    gone: open.filter(({ part }) => isGone(part.id)),
    unsaved: open.length > 0,
    canSave: !saving && waits.length > 0 && waits.every(({ text }) => !overText(text, writing.cap)),
    type: (part: Part, text: string) => {
      const was = drafts[part.id];
      const from = was?.part ?? part;
      if (text === from.text && !was?.since) drop(part.id);
      else
        setDrafts({
          ...drafts,
          [part.id]: { part: from, text, ...(was?.since && { since: was.since }) },
        });
    },
    /** One after the other: each is a change of the same file. */
    save: async () => {
      setSaving(true);
      for (const draft of waits) await send(draft, () => writes.save(draft.part, draft.text));
      setSaving(false);
    },
    keepMine: (draft: Draft) =>
      send(draft, () => writes.save(draft.since ?? draft.part, draft.text)),
    keepSaved: async (draft: Draft) => {
      await queryClient.invalidateQueries({ queryKey: writingQuery.queryKey });
      drop(draft.part.id);
    },
    addAgain: (draft: Draft) => send(draft, () => writes.addAgain(draft.part, draft.text)),
    drop,
  };
}

export type PartDrafts = ReturnType<typeof useDrafts>;
