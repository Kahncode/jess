import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeModels, modelAnswers } from "@/test/fake-models";
import { fakeSettings } from "@/test/fake-settings";
import type { CostLine } from "./data";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const line = (
  kind: CostLine["kind"],
  key: string | null,
  name: string | null,
  cost: number,
): CostLine => ({ kind, key, name, cost, calls: 1 });

function show(used: number, address: string) {
  const breakdown = {
    by_use: [
      line("role", "chat", null, 6.4),
      line("routine", "mail.sort", "the sorting of new mail", 2.2),
      line("project", "gone", null, 0.004),
    ],
    by_space: [line("space", "w", "Work", 8.4), line("space", null, null, 0.2)],
    by_model: [line("model", "cedar/large", "Cedar Large", 9)],
  };
  fakeSettings({}, undefined, modelAnswers(fakeModels({ used, breakdown })));
  return renderAt(address);
}

// On a computer and on a phone, one of which CSS hides
const meters = () => screen.findAllByRole("link", { name: /^Model and search costs this month/ });

it("opens what the month went to from the meter, on any screen", async () => {
  const { router } = show(13.9, "/settings/devices");
  const [meter] = await meters();
  if (!meter) throw new Error("No meter");
  expect(await meters()).toHaveLength(2);
  expect(meter).toHaveTextContent("$13 / $20");
  expect(meter).toHaveAccessibleName("Model and search costs this month: $13.90 of $20");
  fireEvent.click(meter);
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/activity/costs");
  });

  expect(await screen.findByText("$13.90 of $20 in December")).toBeInTheDocument();
  const rows = [...document.querySelectorAll(".line")].map((each) => each.textContent);
  expect(rows).toEqual([
    "Conversations$6.40",
    "The sorting of new mail$2.20",
    "A project since removedunder $0.01",
    "Work$8.40",
    "In no space$0.20",
    "Cedar Large$9",
  ]);
});

it("says when the limit is reached", async () => {
  show(20.4, "/activity/costs");
  const [meter] = await meters();
  expect(meter).toHaveTextContent("$20.40 / $20");
  expect(meter).toHaveAttribute("data-level", "reached");
  expect(meter).toHaveAccessibleName(/The limit is reached$/);
  expect(await screen.findByRole("alert")).toHaveTextContent("What I do by myself has stopped");
});
