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

const press = (key: string, code: string) => {
  fireEvent.keyDown(document.body, { key, code });
};

it("refuses a key another action has, saying what it means, and takes a free one at once", async () => {
  const jess = fakeSettings();
  renderAt("/settings/keys");
  const next = await screen.findByRole("button", { name: "Change the key for Next" });

  fireEvent.click(next);
  expect(next).toHaveTextContent("Press a key");
  press("k", "KeyK");
  expect(screen.getByRole("status")).toHaveTextContent(
    '"k" already means "Previous". Pick another, or change that one first.',
  );
  expect(next).toHaveTextContent("j");

  fireEvent.click(next);
  press("X", "KeyX");
  expect(await screen.findByText('"Next" is now "x".')).toBeInTheDocument();
  // The keys every screen reads, changed before the live stream says so
  expect(next).toHaveTextContent("x");
  expect(jess.writes).toEqual([["PATCH /api/settings", { shortcuts: { next: "x" } }]]);
});

it("rewrites dates and amounts in the region chosen, without reloading", async () => {
  fakeSettings({ settings: { shortcuts: {}, region_override: "GB" } });
  renderAt("/settings/keys");
  const region = await screen.findByRole("combobox", { name: "Written as in" });
  expect(await screen.findByText("17/12/26")).toBeInTheDocument();

  fireEvent.change(region, { target: { value: "US" } });

  expect(await screen.findByText("12/17/26")).toBeInTheDocument();
  expect(screen.getByText("Sunday")).toBeInTheDocument();
});
