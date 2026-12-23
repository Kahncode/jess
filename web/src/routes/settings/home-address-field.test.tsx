import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { HomeAddressField } from "@/routes/settings/home-address-field";

it("is left for the user to type by browsers and password managers", () => {
  render(<HomeAddressField value="" onChange={vi.fn()} />);

  const field = screen.getByRole("textbox", { name: "Home address" });
  expect(field).toHaveAttribute("autocomplete", "off");
  // LastPass fills a field with an address label, whatever its autocomplete says
  expect(field).toHaveAttribute("data-lpignore", "true");
});
