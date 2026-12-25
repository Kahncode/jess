// Whether you have a plan (features §4b): what the step's `done` reads. Apart from the step, which steps.ts shows.

import { api, dataOf } from "@/api/client";
import { liveQuery } from "@/shell/live";

export const firstPlanQuery = liveQuery({
  queryKey: ["first-plan"],
  queryFn: async () => dataOf(await api.GET("/api/plan/first")),
  // An undo of the plan writes its blocks
  tables: ["plan_runs", "blocks"],
});
