// A goal's facts about its number, as its page lists them.

import { useFormat } from "@/shell/format";
import type { Detail } from "../data";
import { useGoal } from "./data";
import { howText, measureText, targetText } from "./words";

/** What is measured, how far it has to go, and how the number is known. */
export function useMeasureFacts(item: Detail): [string, string][] {
  const format = useFormat();
  const goal = useGoal(item);
  if (!goal) return [];
  const how: [string, string] = ["How I know", howText(goal.measure)];
  if (!goal.measure) return [how];
  return [["Measure", measureText(goal.measure)], ["Target", targetText(format, goal)], how];
}
