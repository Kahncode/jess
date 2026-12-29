// What slipped on a day, as it stands now (features §12): its new times, those done after all, and the one Undo.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Slipped = Schemas["SlippedTask"];

export const slippedQuery = (day: string) =>
  liveQuery({
    queryKey: ["slipped", day],
    queryFn: async () =>
      dataOf(await api.GET("/api/plan/slipped/{day}", { params: { path: { day } } })),
    tables: ["change_sets"],
  });
