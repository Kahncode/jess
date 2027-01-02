// A goal (features §3): its date and its number, then how it goes, said from your own readings.

import { expect, test } from "./journey";

const GOAL = "Run 10 km without stopping";

/** A day so many days from now, as the browser's date fields take it. */
function dayFromNow(days: number): string {
  const now = new Date();
  const day = new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate() + days));
  return day.toISOString().slice(0, "2026-12-31".length);
}

test("you add a goal, say how to measure it, and see that it is behind", async ({ jess }) => {
  await jess.getByRole("link", { name: "Projects" }).click();
  await jess.getByRole("button", { name: "Add", exact: true }).first().click();
  const adding = jess.getByRole("form", { name: "Add" });
  await adding.getByRole("button", { name: "Goal" }).click();
  await adding.getByRole("textbox", { name: "Name" }).fill(GOAL);
  await adding.getByLabel("By").fill(dayFromNow(60));
  await adding.getByRole("button", { name: "Add", exact: true }).click();
  await jess.getByRole("button", { name: new RegExp(`^${GOAL}`) }).click();
  await expect(jess.getByText("No number yet").last()).toBeVisible();

  await jess.getByRole("button", { name: "Set a measure" }).last().click();
  const measure = jess.getByRole("form", { name: "How it is measured" });
  await measure.getByLabel("What counts").fill("Longest run");
  await measure.getByLabel("To", { exact: true }).fill("10");
  await measure.getByLabel("In", { exact: true }).fill("km");
  await measure.getByRole("button", { name: "Save" }).click();

  // From 4 km a month ago to 10 in two months, it should be at 6 today
  const progress = jess.getByRole("region", { name: "Progress" });
  for (const [value, days] of [
    ["4", -30],
    ["4.5", 0],
  ] as const) {
    await progress.getByRole("button", { name: "Add a reading" }).click();
    const reading = progress.getByRole("form", { name: "Add a reading" });
    await reading.getByLabel("Longest run, in km").fill(value);
    await reading.getByLabel("When").fill(dayFromNow(days));
    await reading.getByRole("button", { name: "Save" }).click();
    await expect(progress.getByRole("img", { name: `${value} km now` })).toBeVisible();
  }
  await expect(jess.getByText("Behind: 4.5 km, and 6 km by now")).toBeVisible();

  // Kept by Jess, not by the page alone
  await jess.reload();
  await expect(jess.getByText("Behind: 4.5 km, and 6 km by now")).toBeVisible();
});
