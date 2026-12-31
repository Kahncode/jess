import { expect, it } from "vitest";

import { review } from "@/test/fake-routines";
import { type Condition, scheduleFrom, typedStart, type What } from "./starts";

const waits: Condition = { kind: "items.status", item_id: "hall", status: "waiting" };

// A chat can start one on a status the page doesn't offer
it.each<[What, Condition]>([
  ["task_becomes", waits],
  ["task_done", { ...waits, status: "done" }],
  ["task_changes", { ...waits, status: null }],
])("keeps the status a chat gave, until another is chosen: %s", (what, condition) => {
  const event = { on: "condition", condition: waits } as const;
  const typed = typedStart(review({ schedule: { kind: "when_happens", event } }));
  expect(typed.event.what).toBe("task_becomes");
  expect(scheduleFrom({ ...typed, event: { ...typed.event, what } })).toEqual({
    kind: "when_happens",
    event: { on: "condition", condition },
  });
});
