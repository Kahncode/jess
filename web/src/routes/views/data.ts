// The views you keep (features §19b), followed live, and their writes, each with Undo.

import { useMemo } from "react";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";
import { type Filter, type KeptView, toApi } from "./filter";

export const viewsQuery = liveQuery({
  queryKey: ["views"],
  queryFn: async () => dataOf(await api.GET("/api/views")),
  tables: ["kept_views"],
});

export type NewView = Pick<Schemas["NewView"], "name" | "kind" | "asked"> & { filter: Filter };

const REFUSED = { view_name_taken: "You have a view of that name already." };

/** Why a view couldn't be written. */
export const whyNot = (error: unknown) =>
  (error instanceof ApiError && REFUSED[error.code as keyof typeof REFUSED]) ||
  "I couldn't save this view. Try again.";

export function useViewWrites() {
  const write = useWrite();
  return useMemo(() => {
    const at = (id: string) => ({ params: { path: { view_id: id } } });
    return {
      keep: async ({ filter, ...view }: NewView): Promise<KeptView> => {
        const body = { ...view, filter: toApi(filter) };
        return (await write((init) => api.POST("/api/views", { body, ...init }))).value;
      },
      rename: (id: string, name: string) =>
        write((init) => api.PATCH("/api/views/{view_id}", { ...at(id), body: { name }, ...init })),
      change: (id: string, filter: Filter) => {
        const body = { filter: toApi(filter) };
        return write((init) => api.PATCH("/api/views/{view_id}", { ...at(id), body, ...init }));
      },
      move: (id: string, to: number) =>
        write((init) =>
          api.POST("/api/views/{view_id}/move", { ...at(id), body: { to }, ...init }),
        ),
      remove: (id: string) =>
        write((init) => api.DELETE("/api/views/{view_id}", { ...at(id), ...init })),
    };
  }, [write]);
}
