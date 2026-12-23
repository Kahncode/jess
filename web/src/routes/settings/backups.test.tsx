import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { kit, KIT_CODE } from "@/test/fake-kit";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("says whether the current kit is saved, and takes its code until it is", async () => {
  fakeOnboarding({ kit: kit({ version: 4 }) });
  renderAt("/settings/backups");

  const code = await screen.findByRole("textbox", { name: "Check code, from the last line" });
  expect(screen.getByText(/It isn't saved yet/)).toBeInTheDocument();
  fireEvent.change(code, { target: { value: KIT_CODE } });
  fireEvent.click(screen.getByRole("button", { name: "Check the code" }));

  expect(await screen.findByText(/You checked its code the same day/)).toBeInTheDocument();
  expect(code).not.toBeInTheDocument();
});
