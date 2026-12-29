// Your scheduling rules (features §7): one list, whichever page set them, and what changes them. Each change saves at
// once, with Undo.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, dataOf, type Schemas } from "@/api/client";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";
import { useWrite } from "@/shell/undo-context";

export type Rule = Schemas["RuleView"];
/** What a rule may be made to say here: one in your own words says so only through its card. */
export type Parameters = Exclude<Rule["parameters"], { kind: "own_words" }>;
export type Kind = Parameters["kind"];
export type Strength = Schemas["Strength"];
export type Scope = Schemas["Scope"];

export const rulesQuery = liveQuery({
  queryKey: ["rules"],
  queryFn: async () => dataOf(await api.GET("/api/rules")),
  // It names the space or the item a rule is for
  tables: ["rules", "rule_windows", "spaces", "items"],
});

const REFUSED = {
  rule_exists: "There is a rule of this kind for it already. Change that one.",
  not_found: "It was removed meanwhile.",
  item_dropped: "This project was dropped.",
};

export function useRules() {
  const { data } = useQuery(rulesQuery);
  const queryClient = useQueryClient();
  const write = useWrite();
  const [refused, setRefused] = useState("");
  const show = (next: (rules: Rule[]) => Rule[]) => {
    queryClient.setQueryData(rulesQuery.queryKey, (now) => now && next(now));
  };
  /** Whether it was saved: a refusal is said, and the list is as Jess has it. */
  const save = async (send: () => Promise<unknown>) => {
    setRefused("");
    try {
      await send();
      return true;
    } catch (error) {
      setRefused(refusalText(error, REFUSED));
      return false;
    } finally {
      void queryClient.invalidateQueries({ queryKey: rulesQuery.queryKey });
    }
  };
  return {
    rules: data,
    refused,
    change: (
      rule: Rule,
      changes: { parameters?: Parameters; strength?: Strength; is_on?: boolean },
    ) => {
      const path = { rule_id: rule.id };
      show((rules) => rules.map((each) => (each.id === rule.id ? { ...each, ...changes } : each)));
      return save(() =>
        write((init) =>
          api.PATCH("/api/rules/{rule_id}", { params: { path }, body: changes, ...init }),
        ),
      );
    },
    add: (parameters: Parameters, scope: Scope = {}) => {
      const body = { parameters, applies_to: scope, strength: "when_possible" as const };
      return save(() => write((init) => api.POST("/api/rules", { body, ...init })));
    },
    remove: (rule: Rule) => {
      const path = { rule_id: rule.id };
      show((rules) => rules.filter((each) => each.id !== rule.id));
      return save(() =>
        write((init) => api.DELETE("/api/rules/{rule_id}", { params: { path }, ...init })),
      );
    },
  };
}

export type Rules = ReturnType<typeof useRules>;
