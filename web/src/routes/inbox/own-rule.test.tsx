import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests } from "@/test/inbox";

inboxTests();

it("shows your week with the times a rule in your own words rules out, and what would move", async () => {
  const friday = {
    day: "2026-12-25",
    events: [
      { starts_at: "2026-12-25T09:00:00Z", ends_at: "2026-12-25T10:00:00Z", title: "Dentist" },
    ],
    planned: [
      {
        starts_at: "2026-12-25T13:00:00Z",
        ends_at: "2026-12-25T14:00:00Z",
        title: "Call Marta",
        against: true,
      },
    ],
    ruled_out: [
      {
        starts_at: "2026-12-25T11:00:00Z",
        ends_at: "2026-12-25T17:00:00Z",
        modes: ["call"],
        rather_not: false,
      },
    ],
  };
  const quiet = { day: "2026-12-26", events: [], planned: [], ruled_out: [] };
  const asked = card(
    "own",
    {
      template: "approve",
      title: "Add this scheduling rule?",
      facts: [{ label: "Your words", value: "No calls on Friday afternoons" }],
      yes_label: "Add",
      no_label: "Keep as is",
    },
    {
      kind: "proposals.own_rule",
      beside: {
        kind: "own_rule",
        words: "No calls on Friday afternoons",
        strength: "always",
        applies_to: {},
        instead_of: null,
        week: [friday, quiet],
      },
    },
  );
  fakeJess([asked]);
  renderAt("/inbox");

  await screen.findByRole("heading", { name: "Your week with it" });
  const aside = within(screen.getByRole("complementary"));
  // The quiet day isn't there
  const lines = within(aside.getByRole("region"));
  expect(lines.getByText("Dentist")).toBeInTheDocument();
  expect(lines.getByText("Nothing planned: Calls")).toBeInTheDocument();
  expect(lines.getByText("Call Marta would move")).toBeInTheDocument();
});
