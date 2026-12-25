// Planning the first week to show it (features §4b, §7). It is planned each time the step opens, from what there is
// then, so the step can be left at any time. Nothing is written until `keep`.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, ApiError, send } from "@/api/client";
import { firstPlanQuery } from "@/routes/setup/first-plan/data";
import { CHANGED, NOTHING } from "@/routes/setup/first-plan/words";
import { StepRefused } from "@/routes/setup/step";
import { type PlanResult, type PlanRun, whenEnded } from "@/routes/week/plan/data";
import { endedText, pressText } from "@/routes/week/plan/words";
import { useSay, useUndo } from "@/shell/undo-context";

export type FirstPlan =
  | { view: "planning" }
  /** There is nothing to show, and why. */
  | { view: "nothing"; why: string }
  | { view: "failed"; why: string }
  | { view: "shown"; id: string; result: PlanResult }
  /** It is in your calendar. */
  | { view: "kept" };

function ended(run: PlanRun): FirstPlan {
  if (run.status !== "planned" || !run.result) return { view: "failed", why: endedText(run) };
  if (run.kind === "replan") return { view: "kept" };
  return { view: "shown", id: run.id, result: run.result };
}

function refused(error: unknown): FirstPlan {
  const why = error instanceof ApiError ? NOTHING[error.code ?? ""] : undefined;
  return why ? { view: "nothing", why } : { view: "failed", why: pressText(error) };
}

export function useFirstPlan() {
  const queryClient = useQueryClient();
  const say = useSay();
  const undo = useUndo();
  const { data, isError } = useQuery(firstPlanQuery);
  const kept = isError ? false : data?.kept;
  const [plan, setPlan] = useState<FirstPlan>({ view: "planning" });
  const asked = useRef(false);

  const show = useCallback(async () => {
    setPlan({ view: "planning" });
    try {
      const run = await send((init) => api.POST("/api/plan/first", init));
      setPlan(ended(await whenEnded(queryClient, run.id)));
    } catch (error) {
      setPlan(refused(error));
    }
  }, [queryClient]);

  useEffect(() => {
    if (kept === false && !asked.current) {
      asked.current = true;
      void show();
    }
    // Undone while the step is open, it is planned again
    if (kept) asked.current = false;
  }, [kept, show]);

  /** Write it as it is shown. Refused, with the new plan shown, when something changed since. */
  const keep = async (id: string) => {
    let run: PlanRun;
    try {
      const params = { path: { run_id: id } };
      const started = await send((init) =>
        api.POST("/api/plan/first/{run_id}/keep", { params, ...init }),
      );
      run = await whenEnded(queryClient, started.id);
    } catch (error) {
      throw new StepRefused(pressText(error));
    }
    const now = ended(run);
    if (now.view === "failed") throw new StepRefused(now.why);
    if (now.view === "shown") {
      setPlan(now);
      throw new StepRefused(CHANGED);
    }
    const change = run.change_set_id;
    say("Your plan is in your calendar", change ? () => void undo(change) : undefined);
    await queryClient.invalidateQueries({ queryKey: firstPlanQuery.queryKey });
  };

  return { plan: kept ? ({ view: "kept" } as const) : plan, show, keep };
}
