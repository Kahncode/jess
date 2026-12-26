// What is typed on top of the Brain: the files that hold it, found as you type, and the answer Enter asks for. Only
// Enter calls a chat model, and what is typed next lets its answer go.

import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { askBrain, searchQuery } from "./data";

// Typing goes on: one search for a few letters, not one each
const PAUSE_MS = 250;

/** The value once it stayed the same for a moment; at once when it is emptied. */
function useSettled(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => {
      setSettled(value);
    }, PAUSE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [value]);
  return value && settled;
}

export function useSearch() {
  const [text, setText] = useState("");
  const typed = text.trim();
  const q = useSettled(typed);
  const files = useQuery({
    ...searchQuery(q),
    enabled: q !== "",
    placeholderData: keepPreviousData,
  });
  const { mutate, reset, isPending, ...asked } = useMutation({ mutationFn: askBrain });
  return {
    text,
    type: (next: string) => {
      setText(next);
      reset();
    },
    /** What was found for what is typed now, or a moment ago. */
    files: files.data,
    failed: files.isError,
    ask: () => {
      if (typed && !isPending) mutate(typed);
    },
    asking: isPending,
    answer: asked.data,
    refused: asked.error,
  };
}
