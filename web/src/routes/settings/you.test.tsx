import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeSettings } from "@/test/fake-settings";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("saves your name, home address and home time zone, with Undo", async () => {
  const jess = fakeSettings({
    settings: { shortcuts: {}, name: "Alex", time_zone: "Europe/Paris" },
  });
  renderAt("/settings/you");

  expect(await screen.findByRole("textbox", { name: "Name" })).toHaveValue("Alex");
  fireEvent.change(screen.getByRole("textbox", { name: "Home address" }), {
    target: { value: " 12 Example Street " },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Home time zone" }), {
    target: { value: "Europe/London" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();
  expect(jess.writes).toEqual([
    [
      "PATCH /api/settings",
      { name: "Alex", home_place: "12 Example Street", home_time_zone: "Europe/London" },
    ],
  ]);
});
