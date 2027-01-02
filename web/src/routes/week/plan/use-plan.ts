// Replanning (features §7, D84): starting one, and following it wherever it was started. The live stream says when it
// starts and ends; the page is never held meanwhile.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, send } from "@/api/client";
import { planQuery, type PlanRun, type PlanView, WHILE_RUNNING_MS } from "./data";
import { CUT_SHORT, pressText, refusedText } from "./words";

export interface Planning {
  view: PlanView | undefined;
  /** A replan is under way, whichever device started it. */
  running: boolean;
  replan: () => void;
  /** Plans again with this day kept to your limit, whatever is urgent. */
  keepToLimit: (day: string) => void;
  /** Why the last press, or the replan seen here, planned nothing. */
  problem: string | null;
}

/** Why the replan seen here ended with nothing. Its ids are in order of time: a later one that ended says its own. */
function endedBadly(seen: string | null, { last }: PlanView): string | null {
  if (seen === null) return null;
  if (last?.id === seen) return last.refusal ? refusedText(last.refusal) : null;
  return !last || last.id < seen ? CUT_SHORT : null;
}

/** The replan seen here, once it has planned. */
const plannedBy = (seen: string | null, view: PlanView | undefined) =>
  view?.last?.status === "planned" && view.last.id === seen ? seen : null;

/** `onPlanned`: once a replan seen here has planned. */
export function usePlan({ onPlanned }: { onPlanned: () => void }): Planning {
  const queryClient = useQueryClient();
  const { data: view } = useQuery({
    ...planQuery,
    refetchInterval: ({ state }) => (state.data?.running ? WHILE_RUNNING_MS : false),
  });
  const [pressed, setPressed] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const [seen, setSeen] = useState<string | null>(null);
  const told = useRef<string | null>(null);

  const underWay = view?.running?.kind === "replan" ? view.running.id : null;
  if (underWay !== null && underWay !== seen) {
    setSeen(underWay);
    setRefused(null);
  }
  const planned = underWay ? null : plannedBy(seen, view);
  useEffect(() => {
    if (planned === null || told.current === planned) return;
    told.current = planned;
    onPlanned();
  }, [planned, onPlanned]);

  const start = async (ask: () => Promise<PlanRun>) => {
    setPressed(true);
    setRefused(null);
    try {
      const run = await ask();
      // What was asked before it started would say it had ended
      await queryClient.cancelQueries({ queryKey: planQuery.queryKey });
      queryClient.setQueryData(planQuery.queryKey, (now) => now && { ...now, running: run });
      setSeen(run.id);
    } catch (error) {
      setSeen(null);
      setRefused(pressText(error));
    }
    setPressed(false);
    void queryClient.invalidateQueries({ queryKey: planQuery.queryKey });
  };

  const running = pressed || underWay !== null;
  const replan = () => {
    if (!running) void start(() => send((init) => api.POST("/api/plan/replan", init)));
  };
  const keepToLimit = (day: string) => {
    if (running) return;
    const params = { path: { day } };
    void start(() =>
      send((init) => api.POST("/api/plan/days/{day}/keep-to-limit", { params, ...init })),
    );
  };
  const problem = refused ?? (running || !view ? null : endedBadly(seen, view));
  return { view, running, replan, keepToLimit, problem };
}
