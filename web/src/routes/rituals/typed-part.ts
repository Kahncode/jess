// A part of your own as it is typed: its name, your words, and the page it is kept on.

import type { OwnPart } from "./data";

export interface TypedPart {
  name: string;
  words: string;
  keep: boolean;
  /** Its path; empty while none is picked. */
  page: string;
  /** `page`: on that page itself. Otherwise it is a template, copied each time or each week. */
  copy: "each_week" | "each_time" | "page";
}

export const NEW_PART: TypedPart = {
  name: "",
  words: "",
  keep: false,
  page: "",
  copy: "each_week",
};

export const typedPart = ({ name, words, kept_on: kept }: OwnPart): TypedPart => ({
  name,
  words,
  keep: Boolean(kept),
  page: kept?.page ?? "",
  copy: kept ? (kept.new ?? "page") : "each_week",
});

export const ownPart = ({ name, words, keep, page, copy }: TypedPart): OwnPart => ({
  type: "own",
  name: name.trim(),
  words: words.trim(),
  kept_on: keep ? { page, new: copy === "page" ? null : copy } : null,
});

export const isChanged = (typed: TypedPart, from: TypedPart) =>
  JSON.stringify(ownPart(typed)) !== JSON.stringify(ownPart(from));

/** Its words on one line, for the list: the first of them. */
export function inShort(words: string): string {
  const [first = "", ...more] = words.split("\n");
  const cut = first.length > 100 ? first.slice(0, 100).trimEnd() : first;
  return more.length || cut !== first ? `${cut.replace(/[.,;:]+$/, "")}…` : cut;
}
