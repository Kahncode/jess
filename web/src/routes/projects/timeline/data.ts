// The timeline's data: the items the view's filter finds, with their times, what they come after and how far
// each can slip, worked out by the API and followed live.

import { api, dataOf, type Schemas } from "@/api/client";
import { type Filter, toApi } from "@/routes/views/filter";
import { liveQuery } from "@/shell/live";

export type TimedItem = Schemas["TimelineItem"];
export type TimelineData = Schemas["Timeline"];

/** `today`: what is late and what is still to come change with the day. */
export const timelineQuery = (filter: Filter, today: string) =>
  liveQuery({
    queryKey: ["timeline", { filter, today }],
    queryFn: async () =>
      dataOf(await api.GET("/api/plan/timeline", { params: { query: toApi(filter) } })),
    tables: [
      "items",
      "item_labels",
      "item_links",
      "waiting_on",
      "series",
      "occurrences",
      "blocks",
      // The windows a filter looks for planned times in
      "windows",
      "time_ranges",
      "settings",
      "trips",
    ],
  });
