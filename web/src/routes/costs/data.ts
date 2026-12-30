// What models cost (features §21): the meter, the month's breakdown, your limits, and what one task or project cost.
// The API gives dollars as numbers; the formatter writes them.

import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type CostLine = Schemas["CostLine"];
export type Limit = Schemas["LimitView"];
export type Target = Schemas["Target"];

/** The address of Model and search costs, in Activity. */
export const COSTS = "/activity/costs";

// The month is that of the home time zone, a setting
const SPENT = ["cost_entries", "settings"] as const;

export const meterQuery = liveQuery({
  queryKey: ["costs", "meter"],
  queryFn: async () => dataOf(await api.GET("/api/costs")),
  tables: [...SPENT, "allowances"],
});

export const breakdownQuery = liveQuery({
  queryKey: ["costs", "breakdown"],
  queryFn: async () => dataOf(await api.GET("/api/costs/breakdown")),
  tables: [...SPENT, "items", "spaces", "model_prices"],
});

export const limitsQuery = liveQuery({
  queryKey: ["costs", "limits"],
  queryFn: async () => dataOf(await api.GET("/api/costs/limits")),
  tables: [...SPENT, "allowances", "items", "spaces"],
});

export const itemCostQuery = (id: string) =>
  liveQuery({
    queryKey: ["costs", "item", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/costs/items/{item_id}", { params: { path: { item_id: id } } })),
    tables: [...SPENT, "items"],
  });

/** How much of a limit is used, 0 to 1: a limit of nothing is always reached. */
export function shareOf(used: number, limit: number): number {
  return limit > 0 ? Math.min(1, used / limit) : 1;
}

/** It is the limit on everything, not on one thing. */
export const onEverything = (target: Target): boolean =>
  !target.space_id && !target.project_id && !target.routine && !target.agent_key_id;

/** The limit set on a target, if any. */
export function limitFor(limits: readonly Limit[], target: Target): Limit | undefined {
  const same = (a: string | null | undefined, b: string | null | undefined) =>
    (a ?? null) === (b ?? null);
  return limits.find(
    ({ target: each }) =>
      same(each.space_id, target.space_id) &&
      same(each.project_id, target.project_id) &&
      same(each.routine, target.routine) &&
      same(each.agent_key_id, target.agent_key_id),
  );
}

/** How much that limit is; null: none is set. */
export const limitOn = (limits: readonly Limit[], target: Target): number | null =>
  limitFor(limits, target)?.amount ?? null;

/** An amount as it is typed, "12.50" or "12,50"; null when it isn't one the API takes. */
export function typedAmount(text: string): number | null {
  if (!/^\d{1,6}([.,]\d{1,2})?$/.test(text)) return null;
  const amount = Number(text.replace(",", "."));
  return amount <= 100_000 ? amount : null;
}

/** Set a limit a month, or with null, remove it. */
export function useSetLimit() {
  const write = useWrite();
  const queryClient = useQueryClient();
  return useCallback(
    async (target: Target, amount: number | null) => {
      await write((init) => api.PUT("/api/costs/limits", { body: { target, amount }, ...init }));
      await queryClient.invalidateQueries({ queryKey: ["costs"] });
    },
    [write, queryClient],
  );
}
