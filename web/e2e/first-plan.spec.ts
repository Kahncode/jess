// The first plan (features §4b): tasks entered, the hours drawn, then a plan shown, and in the calendar on a yes alone.

import type { Page } from "@playwright/test";

import { createPasskey, expect, test, write } from "./journey";
import { clock, collisions, minutesOf, nextWeek, PLANNED, planningDesk } from "./planning";

const TASKS = [
  { title: "Write the quote", takes: "2 h", minutes: 120 },
  { title: "Call the plumber", takes: "30 min", minutes: 30 },
  { title: "Sort the photos", takes: "1 h", minutes: 60 },
];
// An hour of the windows editor, in pixels (web/src/components/windows-week.tsx)
const HOUR = 26;

async function enterTasks(page: Page): Promise<void> {
  await page.goto("/projects");
  await page.getByRole("button", { name: "Add", exact: true }).first().click();
  const form = page.getByRole("form", { name: "Add" });
  for (const { title, takes } of TASKS) {
    await form.getByRole("textbox", { name: "Name" }).fill(title);
    await form.getByRole("button", { name: /^Takes/ }).click();
    await page.getByRole("menuitemradio", { name: takes, exact: true }).click();
    await form.getByRole("button", { name: "Add", exact: true }).click();
    await expect(page.getByRole("button", { name: `Done: ${title}` })).toBeVisible();
  }
}

/** Monday's work ends two hours earlier, by dragging its lower edge. */
async function drawHours(page: Page): Promise<void> {
  const work = page.getByRole("button", { name: /^Work, Monday/ });
  await expect(work).toHaveAccessibleName(/09:00 to 18:00/);
  await work.scrollIntoViewIfNeeded();
  const box = await work.boundingBox();
  if (!box) throw new Error("Monday's work isn't drawn");
  const [x, y] = [box.x + box.width / 2, box.y + box.height - 3];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x, y - 2 * HOUR, { steps: 4 });
  await page.mouse.up();
  await expect(work).toHaveAccessibleName(/09:00 to 16:00/);
}

test("you draw your hours and keep your first plan", async ({ page, google }) => {
  test.setTimeout(120_000);
  await createPasskey(page);
  await write(page, "PUT", "/api/onboarding/help", { spaces: ["Work", "Personal"], labels: [] });
  const desk = await planningDesk(page, google);
  await desk.meet("standup", "Standup", 0, "09:00", "10:00");
  await enterTasks(page);

  await page.goto("/setup/windows");
  await drawHours(page);
  await page.getByRole("button", { name: "Use this week" }).click();
  await expect(page.getByRole("heading", { name: "Tell me what's on your mind" })).toBeVisible();
  await page.getByRole("button", { name: "Skip for now" }).click();

  await expect(page.getByRole("heading", { name: "Your first plan" })).toBeVisible();
  const keep = page.getByRole("button", { name: "Put it in my calendar" });
  await expect(keep).toBeEnabled(PLANNED);
  const shown = await page.getByRole("listitem").allInnerTexts();
  for (const { title } of TASKS) expect(shown.join("\n")).toContain(title);
  expect(await desk.blocks()).toEqual([]);

  await keep.click();
  // Written, the step goes on to the next one
  const next = page.getByRole("heading", { name: "Keep a copy somewhere safe" });
  await expect(next).toBeVisible(PLANNED);
  const blocks = await desk.blocks();
  for (const { title, minutes } of TASKS) {
    const its = blocks.filter((block) => block.title === title);
    expect(its.reduce((sum, block) => sum + minutesOf(block), 0)).toBe(minutes);
  }
  // Exactly what was shown, in its order
  expect(blocks).toHaveLength(shown.length);
  for (const [n, { title, starts }] of blocks.entries()) {
    expect(shown[n]).toContain(clock(starts));
    expect(shown[n]).toContain(title);
  }
  expect(collisions(blocks, await desk.main())).toEqual([]);
  expect(blocks[0]?.starts.getTime()).toBeGreaterThanOrEqual(nextWeek(0, "10:00").getTime());
});
