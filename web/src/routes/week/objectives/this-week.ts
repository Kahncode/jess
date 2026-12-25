// Do it this week, on the page of a task or project: whether it is an objective for this week, and changing that.

import { useQuery } from "@tanstack/react-query";

import { useFormat } from "@/shell/format";
import { weekOf } from "../data";
import { objectivesQuery, useObjectiveWrites } from "./data";

export function useThisWeek(item: { id: string; title: string }) {
  const format = useFormat();
  const today = format.dayKey(new Date());
  const first = weekOf(today, format.firstDayOfWeek())[0] ?? today;
  const { data } = useQuery(objectivesQuery(first));
  const writes = useObjectiveWrites(first, "this week");
  return {
    chosen: data?.objectives.some((objective) => objective.item.id === item.id) ?? false,
    choose: () => writes.choose(item),
    remove: () => writes.remove(item),
  };
}

export type ThisWeek = ReturnType<typeof useThisWeek>;
