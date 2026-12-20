// The gallery shows every component; each control in it is a native one, reached with the keyboard, with a name.
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { GalleryPage } from "@/gallery/gallery";

it("names every control, and uses only controls the keyboard reaches", () => {
  const { container } = render(<GalleryPage />);
  const controls = ["button", "link", "textbox", "meter", "img", "dialog"].flatMap((role) =>
    screen.queryAllByRole(role),
  );
  expect(controls.length).toBeGreaterThan(50);
  for (const control of controls)
    expect(control, control.outerHTML.slice(0, 80)).toHaveAccessibleName();
  // Nothing clickable that the keyboard can't reach: no tabindex below 0, every button and link native
  expect(
    container.querySelectorAll('[tabindex^="-"], [role="button"], a:not([href])'),
  ).toHaveLength(0);
});
