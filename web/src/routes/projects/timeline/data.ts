// The timeline's data: the items of a project, or of all in a space, with their times, what they come after and how far
// each can slip, worked out by the API and followed live.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type TimedItem = Schemas["TimelineItem"];
export type TimelineData = Schemas["Timeline"];

/** `today`: what is late and what is still to come change with the day. */
export const timelineQuery = (space: string | null, project: string | undefined, today: string) =>
  liveQuery({
    queryKey: ["timeline", { space, project, today }],
    queryFn: async () => {
      const query = { space_id: space, project_id: project ?? null };
      return dataOf(await api.GET("/api/plan/timeline", { params: { query } }));
    },
    tables: [
      "items",
      "item_links",
      "waiting_on",
      "series",
      "occurrences",
      "blocks",
      "settings",
      "trips",
    ],
  });
