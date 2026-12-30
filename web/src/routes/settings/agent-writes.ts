// What an agent's page changes: what its key may do, saved at once with Undo; a new key and its end, which have none.

import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, type Schemas, send } from "@/api/client";
import { type AgentPage, agentQuery, AGENTS_KEY, REFUSED } from "@/routes/settings/agents-data";
import { refusalText } from "@/routes/settings/data";
import { readAgain } from "@/shell/live";
import { useSay, useWrite } from "@/shell/undo-context";

type Changes = Pick<
  Partial<AgentPage>,
  | "can_read"
  | "can_add"
  | "can_update"
  | "can_talk"
  | "trusted"
  | "space_ids"
  | "ends_on"
  | "most_a_month"
>;

/** What is still being saved, less this change, unless it changed again since. */
function without(pending: Changes, saved: Changes): Changes {
  const left = Object.entries(pending).filter(
    ([name, value]) => saved[name as keyof Changes] !== value,
  );
  return Object.fromEntries(left);
}

export function useAgentWrites(key: AgentPage) {
  const write = useWrite();
  const say = useSay();
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<Changes>({});
  const [refused, setRefused] = useState("");
  const at = { params: { path: { key_id: key.id } } };

  const change = async (changes: Changes) => {
    setRefused("");
    setPending((now) => ({ ...now, ...changes }));
    try {
      await write((init) => api.PATCH("/api/agents/{key_id}", { ...at, body: changes, ...init }));
      await readAgain(queryClient, AGENTS_KEY);
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
    }
    setPending((now) => without(now, changes));
  };
  /** Its new key, with its secret: for the page's state alone. */
  const replace = async (): Promise<Schemas["ShownKey"] | undefined> => {
    setRefused("");
    try {
      const { value } = await send((init) =>
        api.POST("/api/agents/{key_id}/replace", { ...at, ...init }),
      );
      void queryClient.invalidateQueries({ queryKey: AGENTS_KEY });
      return value;
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
      return undefined;
    }
  };
  const remove = async (): Promise<boolean> => {
    setRefused("");
    try {
      await send((init) => api.DELETE("/api/agents/{key_id}", { ...at, ...init }));
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
      return false;
    }
    say(`Removed ${key.name}`);
    queryClient.removeQueries({ queryKey: agentQuery(key.id).queryKey });
    void queryClient.invalidateQueries({ queryKey: AGENTS_KEY, exact: true });
    return true;
  };
  return { shown: { ...key, ...pending }, refused, setRefused, change, replace, remove };
}
