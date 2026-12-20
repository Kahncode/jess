import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";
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

it("shows the settings again once they change elsewhere, as after an Undo", async () => {
  const jess = fakeSettings({
    settings: { shortcuts: {}, name: "Alex", time_zone: "Europe/Paris" },
  });
  renderAt("/settings/you");

  const name = await screen.findByRole("textbox", { name: "Name" });
  fireEvent.change(name, { target: { value: "Sam" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();

  jess.settings = { ...jess.settings, name: "Alex" };
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["settings"] });
  });

  await waitFor(() => {
    expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Alex");
  });
});
