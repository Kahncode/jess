// Jess's menu (D37): the android opens it, and it leads to the screens that have no tab. Only a browser that lays the page
// out can tell that the android has a size, so can be seen and pressed.

import { expect, test } from "./journey";

test("you open Chats and Settings from Jess's menu", async ({ jess }, { project }) => {
  const android = jess.getByRole("button", { name: "Jess's menu" });
  const menu = jess.getByRole("navigation", { name: "Jess's menu" });
  const size = project.name === "phone" ? 48 : 72;
  const press = () => (project.name === "phone" ? android.tap() : android.click());

  for (const screen of ["Chats", "Settings"]) {
    await press();
    await menu.getByRole("link", { name: screen }).click();
    await expect(jess.getByRole("heading", { name: screen, level: 1 })).toBeVisible();
    await expect(menu).toBeHidden();
    expect(await android.boundingBox()).toMatchObject({ width: size, height: size });
  }
});
