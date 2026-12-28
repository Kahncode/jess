// The writes of How you write: a part saved from the version it was typed over, added, and removed.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, type Schemas } from "@/api/client";
import { useWrite } from "@/shell/undo-context";
import { type NewPart, type Part, type Writing, writingQuery } from "./data";

type Saved = Schemas["Written_WritingView_"];

const scopeOf = ({ name, channel, connection_id, audience, people, companies }: Part) => ({
  name,
  channel: channel ?? null,
  connection_id: connection_id ?? null,
  audience,
  people,
  companies,
});

export interface PartWrites {
  save: (part: Part, text: string) => Promise<Writing>;
  add: (part: NewPart) => Promise<Writing>;
  /** One removed since, with this text. */
  addAgain: (part: Part, text: string) => Promise<Writing>;
  remove: (part: Part) => Promise<Writing>;
}

/** Each gives the page as it then is, or throws the API's refusal. `everywhere`: the id of the part that always is there. */
export function usePartWrites(everywhere: string): PartWrites {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const show = ({ value }: Saved) => {
      queryClient.setQueryData(writingQuery.queryKey, value);
      return value;
    };
    const add = async (body: NewPart) =>
      show(await write((init) => api.POST("/api/writing/parts", { body, ...init })));
    return {
      add,
      addAgain: (part, text) => add({ ...scopeOf(part), text }),
      save: async (part, text) => {
        const base_version = part.version;
        if (part.id === everywhere) {
          const body = { text, base_version };
          return show(await write((init) => api.PUT("/api/writing/everywhere", { body, ...init })));
        }
        const params = { path: { part_id: part.id } };
        const body = { part: { ...scopeOf(part), text }, base_version };
        return show(
          await write((init) => api.PUT("/api/writing/parts/{part_id}", { params, body, ...init })),
        );
      },
      remove: async (part) => {
        const params = { path: { part_id: part.id }, query: { base_version: part.version } };
        return show(
          await write((init) => api.DELETE("/api/writing/parts/{part_id}", { params, ...init })),
        );
      },
    };
  }, [write, queryClient, everywhere]);
}
