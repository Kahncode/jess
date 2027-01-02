// How a goal is measured, among its facts (plan-item-2-page.js), and where that is changed.

import { Button } from "@/components/button";
import type { Detail } from "../data";
import type { More } from "../page/more";
import { OPEN } from "../statuses";
import { useGoal } from "./data";
import { MeasureForm } from "./measure-form";

/** Changing how a goal is measured, among its facts. */
export function MeasurePart({ item, more }: { item: Detail; more: More }) {
  const goal = useGoal(item);
  if (!goal || !OPEN.includes(item.status)) return null;
  if (more.panel === "measure")
    return (
      <MeasureForm
        goal={goal}
        onClose={() => {
          more.setPanel(null);
        }}
      />
    );
  return (
    <div>
      <Button
        action="edit"
        small
        onClick={() => {
          more.setPanel("measure");
        }}
      >
        {goal.measure ? "Change the measure" : "Set a measure"}
      </Button>
    </div>
  );
}
