// A task (features §5), from its name to done.

import { expect, test } from "./journey";

test("you add a task, and finish it", async ({ jess }) => {
  await jess.getByRole("link", { name: "Projects" }).click();
  await jess.getByRole("button", { name: "Add", exact: true }).first().click();
  await jess.getByRole("textbox", { name: "Name" }).fill("Call the plumber");
  await jess.getByRole("textbox", { name: "Name" }).press("Enter");

  const done = jess.getByRole("button", { name: "Done: Call the plumber" });
  await expect(done).toHaveAttribute("aria-pressed", "false");
  await done.click();
  await expect(done).toHaveAttribute("aria-pressed", "true");

  // Kept by Jess, not by the page alone: finished, it leaves the open tasks
  await expect(jess.getByRole("status").getByRole("button", { name: "Undo" })).toBeVisible();
  await jess.reload();
  await expect(jess.getByRole("heading", { name: "Projects", exact: true })).toBeVisible();
  await expect(jess.getByRole("heading", { name: "Nothing open" })).toBeVisible();
});
