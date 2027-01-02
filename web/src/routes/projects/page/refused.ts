// Why a change to an item was refused, in words: what would wait for itself is named, with each item it goes through.

import { ApiError } from "@/api/client";

interface ChainItem {
  id: string;
  title: string;
  /** It is in the next one, and waits with it, rather than for it. */
  is_in_next: boolean;
}

export const FAILED = "That didn't go through. Try again.";

/** `here`: the item whose page shows it, called "this one". */
export function refusedWords(error: unknown, here?: string): string {
  const { code, body } = error instanceof ApiError ? error : { code: null, body: null };
  if (code === "blocks_what_is_in_it") return "Something can't wait for what it is in.";
  const chain = (body as { chain?: ChainItem[] } | null)?.chain;
  if (code !== "blocks_loop" || !chain || chain.length < 2) return FAILED;
  const words = chain.map(({ id, title, is_in_next }, index) => {
    const name = id !== here ? `"${title}"` : index ? "this one" : "This one";
    if (index === chain.length - 1) return name;
    if (is_in_next) return `${name}${index ? ", which" : ""} is in `;
    return `${name}${index ? ", which waits" : " already waits"} for `;
  });
  return `${words.join("")}. They can't wait for each other.`;
}
