// Going to what a reply opened (features §19b), such as your list with a filter, while you follow the reply.

import { useRouter } from "@tanstack/react-router";
import { useEffect, useRef } from "react";

import type { Chat } from "./data";

/** The app's own list or week. Code writes these addresses, and nothing else is followed. */
export const ours = (opens: string | null | undefined): string | null =>
  opens && /^\/(projects|week)\?/.test(opens) ? opens : null;

/** Goes to what the reply opened, once it ends. Not for one that had ended when the chat was opened. */
export function useGoThere({ replying, messages }: Pick<Chat, "replying" | "messages">) {
  const router = useRouter();
  const followed = useRef<string | null>(null);
  useEffect(() => {
    const run = followed.current;
    followed.current = replying;
    if (run === null || run === replying) return;
    const to = ours(messages.find(({ work }) => work?.run_id === run)?.work?.opens);
    if (to) router.history.push(to);
  }, [replying, messages, router]);
}
