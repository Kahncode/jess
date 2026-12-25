// The plan as Jess has it (features §7): the replan under way, the last one, what didn't fit, and the times an
// appointment pushed aside.

import { type QueryClient, QueryObserver } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type PlanView = Schemas["PlanView"];
export type PlanRun = Schemas["PlanRunView"];
export type PlanResult = Schemas["PlanResult"];
export type LeftOut = Schemas["DidNotFit"];
export type Displaced = Schemas["Displaced"];
export type Refusal = Schemas["Refusal"];

/** How often a run under way is asked about, in case the live stream stopped. */
export const WHILE_RUNNING_MS = 4000;

export const planQuery = liveQuery({
  queryKey: ["plan"],
  queryFn: async () => dataOf(await api.GET("/api/plan")),
  tables: ["plan_runs", "blocks", "items", "plan_exceptions", "change_sets", "calendar_events"],
});

const runQuery = (id: string) =>
  liveQuery({
    queryKey: ["plan-run", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/plan/runs/{run_id}", { params: { path: { run_id: id } } })),
    tables: ["plan_runs"],
  });

/** The run once it has ended. */
export function whenEnded(queryClient: QueryClient, id: string): Promise<PlanRun> {
  return new Promise((resolve) => {
    const observer = new QueryObserver(queryClient, {
      ...runQuery(id),
      refetchInterval: WHILE_RUNNING_MS,
    });
    const stop = observer.subscribe(({ data }) => {
      if (!data || data.status === "running") return;
      stop();
      resolve(data);
    });
  });
}
