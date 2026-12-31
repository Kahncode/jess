// The evening wrap (features §10, §12): a task that slipped has its new time there, and its one Undo puts it back.

import { expect, read, test, write } from "./journey";
import {
  addTask,
  dayOf,
  PLANNED,
  planningDesk,
  replan,
  routineOf,
  runNow,
  timesOf,
  untilOn,
} from "./planning";

const TASK = "Write the report";
const HOUR_MS = 3_600_000;

interface SlippedDay {
  tasks: { title: string; change_set_id: string | null; now: object | null }[];
}

test("the wrap moves a task that slipped, and Undo brings it back", async ({ jess, google }) => {
  test.setTimeout(240_000);
  const desk = await planningDesk(jess, google);
  await addTask(jess, TASK, 60);
  await replan(jess);
  await untilOn(jess, "plan.slipped");

  // Its time passed without it being done
  const [block] = await desk.blocks();
  if (!block) throw new Error("Nothing was planned");
  const starts = new Date(Math.floor(Date.now() / HOUR_MS) * HOUR_MS - 4 * HOUR_MS);
  await desk.move(block, starts, new Date(starts.getTime() + HOUR_MS));
  // Its own alone: the weekly review has its time in the plan too, once the routines are on
  const its = async () => timesOf((await desk.blocks()).filter(({ title }) => title === TASK));
  const slipped = await its();

  await runNow(jess, "plan.slipped");
  const isMoved = async () => {
    const { tasks } = await read<SlippedDay>(jess, `/api/plan/slipped/${dayOf(starts)}`);
    return tasks.some((each) => each.title === TASK && each.change_set_id && each.now);
  };
  await expect.poll(isMoved, PLANNED).toBe(true);
  await expect.poll(its, PLANNED).not.toEqual(slipped);

  await write(jess, "POST", "/api/routines/keep-shipped", { off: [] });
  await runNow(jess, await routineOf(jess, "wrap"));
  await jess.goto("/today");
  await expect(jess.getByRole("heading", { level: 1, name: /slipped/ })).toBeVisible(PLANNED);
  const task = jess.getByRole("group", { name: TASK });
  await expect(task).toBeVisible();
  await expect(task.getByText("No new time yet")).toHaveCount(0);

  await jess.getByRole("button", { name: `Undo the new time of ${TASK}` }).click();
  await expect(task.getByText("No new time yet")).toBeVisible();
  await expect.poll(its, PLANNED).toEqual(slipped);
});
