// The reply being written (tech §1.16): the stream of its run, from its first word, so opening a chat halfway, or again
// after a reload, shows all of it so far. The browser comes back by itself after a cut, from where it was.

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

export interface Reply {
  runId: string;
  text: string;
  /** What Jess is using now, as the API names it. */
  tool: string | null;
}

const parsed = (event: Event) =>
  JSON.parse((event as MessageEvent<string>).data) as Record<string, string>;

/** The reply of this run so far. null: nothing replies. */
export function useReply(chatId: string, runId: string | null): Reply | null {
  const queryClient = useQueryClient();
  const [reply, setReply] = useState<Reply | null>(null);
  useEffect(() => {
    if (runId === null) return;
    const stream = new EventSource(`/api/runs/${runId}/events`);
    let now: Reply = { runId, text: "", tool: null };
    const set = (more: Partial<Reply>) => {
      now = { ...now, ...more };
      setReply(now);
    };
    const refetch = () => void queryClient.invalidateQueries({ queryKey: ["chat", chatId] });
    stream.addEventListener("tokens", (event) => {
      set({ text: now.text + (parsed(event).text ?? ""), tool: null });
    });
    stream.addEventListener("restart", (event) => {
      set({ text: parsed(event).text ?? "" });
    });
    stream.addEventListener("tool_call", (event) => {
      const { tool = null, status } = parsed(event);
      set({ tool: status === "running" ? tool : null });
    });
    stream.addEventListener("question", refetch);
    stream.addEventListener("read", refetch);
    stream.addEventListener("end", () => {
      // Or the browser would open it again, for a run that is over
      stream.close();
      refetch();
    });
    return () => {
      stream.close();
    };
  }, [chatId, runId, queryClient]);
  return runId === null ? null : reply?.runId === runId ? reply : { runId, text: "", tool: null };
}
