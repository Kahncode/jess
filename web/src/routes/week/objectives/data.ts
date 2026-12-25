// The objectives of a week (features §7, D83): the items chosen for it, what is suggested, and choosing.

import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { type Call, useWrite, type Written } from "@/shell/undo-context";

export type Objective = Schemas["Objective"];
export type Suggestion = Schemas["Chosen"];
export type Found = Schemas["FoundItem"];

const KEY = "objectives";
const path = (week: string) => ({ params: { path: { week } } });

/** `week`: its first day, as the device's formats have it. */
export const objectivesQuery = (week: string) =>
  liveQuery({
    queryKey: [KEY, week],
    queryFn: async () => dataOf(await api.GET("/api/weeks/{week}/objectives", path(week))),
    tables: [
      "week_objectives",
      "items",
      "blocks",
      "series",
      "occurrences",
      "waiting_on",
      "settings",
    ],
  });

/** Open items that hold what is typed. */
export const foundQuery = (week: string, q: string) =>
  liveQuery({
    queryKey: ["objectives-found", week, q],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/weeks/{week}/objectives/found", {
          params: { path: { week }, query: { q } },
        }),
      ),
    tables: ["week_objectives", "items"],
  });

/** What changes a week's list. `called`: the week in a sentence, "this week". */
export function useObjectiveWrites(week: string, called: string) {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useMemo(() => {
    const send = async <T extends Written>(call: Call<T>, said: () => string) => {
      const done = await write(call, said);
      void queryClient.invalidateQueries({ queryKey: [KEY] });
      return done;
    };
    return {
      choose: (item: { id: string; title: string }) =>
        send(
          (init) =>
            api.POST("/api/weeks/{week}/objectives", {
              ...path(week),
              body: { item_ids: [item.id] },
              ...init,
            }),
          () => `"${item.title}" is an objective for ${called}`,
        ),
      add: (title: string, spaceId: string) =>
        send(
          (init) =>
            api.POST("/api/weeks/{week}/objectives/new", {
              ...path(week),
              body: { title, body: "", preset: "task", space_id: spaceId },
              ...init,
            }),
          () => `Added "${title}" for ${called}`,
        ),
      remove: (item: { id: string; title: string }) =>
        send(
          (init) =>
            api.DELETE("/api/weeks/{week}/objectives/{item_id}", {
              params: { path: { week, item_id: item.id } },
              ...init,
            }),
          () => `"${item.title}" isn't an objective for ${called} any more`,
        ),
      /** The suggestions kept, and those left, which stop being suggested. */
      settle: (kept: string[], left: string[]) =>
        send(
          (init) =>
            api.POST("/api/weeks/{week}/suggestions", {
              ...path(week),
              body: { kept, left },
              ...init,
            }),
          () => (kept.length ? `Kept ${String(kept.length)} for ${called}` : "Kept none of them"),
        ),
    };
  }, [write, queryClient, week, called]);
}

export type ObjectiveWrites = ReturnType<typeof useObjectiveWrites>;
