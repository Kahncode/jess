import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests } from "@/test/inbox";

inboxTests();

it("shows a typical day off with what is planned in the hours your rules open", async () => {
  const typical = {
    which: "typical",
    day: "2026-12-25",
    events: [],
    planned: [
      { starts_at: "2026-12-25T18:00:00Z", ends_at: "2026-12-25T18:30:00Z", title: "Invoice" },
    ],
    closed: [{ starts_at: "2026-12-24T23:00:00Z", ends_at: "2026-12-25T18:00:00Z" }],
    open: [{ starts_at: "2026-12-25T18:00:00Z", ends_at: "2026-12-25T20:00:00Z" }],
  };
  const back = { which: "back", day: "2026-12-26", events: [], planned: [], closed: [], open: [] };
  const asked = card(
    "rules",
    {
      template: "approve",
      title: "Use these rules while you're off?",
      facts: [{ label: "Any other time", value: "Nothing is planned" }],
      yes_label: "Use these rules",
      no_label: "Leave it fully off",
    },
    {
      kind: "time_off.rules",
      beside: {
        kind: "time_off_rules",
        spaces: ["Work"],
        first: "2026-12-25",
        last: "2026-12-25",
        days: [typical, back],
      },
    },
  );
  fakeJess([asked]);
  renderAt("/inbox");

  await screen.findByRole("heading", { name: "Your days with these rules" });
  const aside = within(screen.getByRole("complementary"));
  const day = within(aside.getByRole("region", { name: /^A typical day off/ }));
  expect(day.getAllByRole("listitem").map((each) => each.textContent)).toEqual([
    expect.stringContaining("Off, nothing planned"),
    expect.stringContaining("Open to what your rules allow"),
    expect.stringContaining("Invoice"),
  ]);
  expect(aside.getByText("Nothing planned yet.")).toBeVisible();
});
