// The sources: the files you added and the threads gone through (docs/as-built/sources.md). Their names and texts are
// someone else's words: only ever text.

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type SourceText = Schemas["SourceText"];
export type PassageOf = Schemas["PassageOf"];

/** How many passages the API gives at a time. */
export const PASSAGES = 100;

/** The first position of the part that holds this passage. */
export const partOf = (position: number) => Math.floor(position / PASSAGES) * PASSAGES;

/** A source, with the passages from this position. */
export const sourceQuery = (id: string, position = 0) =>
  liveQuery({
    queryKey: ["source", id, position],
    queryFn: async () => {
      const params = { path: { source_id: id }, query: { position } };
      return dataOf(await api.GET("/api/sources/{source_id}", { params }));
    },
    tables: ["sources"],
  });

/** Whether it was deleted, rather than Jess not answering. */
export const isGone = (error: Error | null) => error instanceof ApiError && error.status === 404;

/** Where an item came from: the passages that led to it. */
export const itemSourcesQuery = (id: string) =>
  liveQuery({
    queryKey: ["item", id, "sources"],
    queryFn: async () => {
      const params = { path: { item_id: id } };
      return dataOf(await api.GET("/api/items/{item_id}/sources", { params }));
    },
    tables: ["sources", "items"],
  });

export const fileAt = (id: string) => `/api/sources/${encodeURIComponent(id)}/file`;
export const sourceAt = (id: string) => `/sources/${encodeURIComponent(id)}`;
