// Which of the suggested objectives you unticked, until you go on: kept on the device, so leaving the review and coming
// back shows them as you left them.

import { useState } from "react";

const keyOf = (reviewId: string) => `jess-review-left:${reviewId}`;

function read(reviewId: string): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(keyOf(reviewId)) ?? "[]");
    return Array.isArray(value) ? value.filter((id) => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function keep(reviewId: string, left: readonly string[]) {
  try {
    if (left.length) localStorage.setItem(keyOf(reviewId), JSON.stringify(left));
    else localStorage.removeItem(keyOf(reviewId));
  } catch {
    // They then last as long as the page
  }
}

export function useSuggestionTicks(reviewId: string) {
  const [left, setLeft] = useState(() => read(reviewId));
  const set = (next: string[]) => {
    keep(reviewId, next);
    setLeft(next);
  };
  return {
    isOn: (id: string) => !left.includes(id),
    toggle: (id: string) => {
      set(left.includes(id) ? left.filter((each) => each !== id) : [...left, id]);
    },
    /** They were settled. */
    clear: () => {
      set([]);
    },
  };
}

export type SuggestionTicks = ReturnType<typeof useSuggestionTicks>;
