// Which of the suggested objectives you were shown and which you unticked, until they are settled: kept on the device, so
// leaving the review and coming back shows them as you left them.

import { useState } from "react";

const leftKey = (reviewId: string) => `jess-review-left:${reviewId}`;
const shownKey = (reviewId: string) => `jess-review-shown:${reviewId}`;

function read(key: string): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? value.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function keep(key: string, ids: readonly string[]) {
  try {
    if (ids.length) localStorage.setItem(key, JSON.stringify(ids));
    else localStorage.removeItem(key);
  } catch {
    // They then last as long as the page
  }
}

/** Ids kept on the device under `key`. */
function useKeptIds(key: string) {
  const [ids, setIds] = useState(() => read(key));
  const set = (next: string[]) => {
    keep(key, next);
    setIds(next);
  };
  return [ids, set] as const;
}

export function useSuggestionTicks(reviewId: string) {
  const [left, setLeft] = useKeptIds(leftKey(reviewId));
  const [shown, setShown] = useKeptIds(shownKey(reviewId));
  return {
    isOn: (id: string) => !left.includes(id),
    toggle: (id: string) => {
      setLeft(left.includes(id) ? left.filter((each) => each !== id) : [...left, id]);
    },
    wasShown: (id: string) => shown.includes(id),
    /** You left them for another part, not settled yet. */
    show: setShown,
    /** They were settled. */
    clear: () => {
      setLeft([]);
      setShown([]);
    },
  };
}

export type SuggestionTicks = ReturnType<typeof useSuggestionTicks>;
