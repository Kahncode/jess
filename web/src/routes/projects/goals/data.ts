// A goal's number (features §3, D204): where it is, where it should be by now, its readings, and how it is measured.

import { useQuery } from "@tanstack/react-query";

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";
import { type Item, isGoal } from "../data";

export type GoalNumber = Schemas["GoalNumber"];
export type Goal = Schemas["GoalDetail"];
export type Measure = Schemas["MeasureView"];
export type NewMeasure = Schemas["NewMeasure"];

// The work done counts tasks, their links and the times they repeat
const TABLES = [
  "items",
  "item_links",
  "series",
  "occurrences",
  "measures",
  "measure_readings",
  "measure_looks",
  "settings",
];

/** Every open goal by its id, those in another goal too. */
export const goalsQuery = liveQuery({
  queryKey: ["goals"],
  queryFn: async () => {
    const goals = dataOf(await api.GET("/api/goals"));
    const all = goals.flatMap((goal): GoalNumber[] => [goal, ...goal.key_results]);
    return new Map(all.map((goal) => [goal.id, goal]));
  },
  tables: TABLES,
});

const goalQuery = (id: string) =>
  liveQuery({
    queryKey: ["goal", id],
    queryFn: async () =>
      dataOf(await api.GET("/api/goals/{item_id}", { params: { path: { item_id: id } } })),
    tables: TABLES,
  });

/** The number of an item that is a goal; undefined for any other, and until it is read. */
export function useGoal(item: Pick<Item, "id" | "preset" | "status">): Goal | undefined {
  const enabled = isGoal(item) && item.status !== "dropped";
  return useQuery({ ...goalQuery(item.id), enabled }).data;
}
