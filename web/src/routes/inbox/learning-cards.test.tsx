import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const GARDEN = card(
  "garden",
  {
    template: "confirm",
    title: "Do you want a label for Garden?",
    line: "Several of your tasks are about it, and none of your labels fit.",
    yes_label: "Add the label",
    no_label: "No label for this",
  },
  {
    kind: "labels.suggest",
    beside: {
      kind: "label",
      items: [
        { item_id: "t1", title: "Prune the roses", where: "Home" },
        { item_id: "t2", title: "Order seeds", where: "Home" },
        { item_id: "t3", title: "Fix the hose", where: "Terrace" },
      ],
    },
  },
);
const PICTURES = card(
  "pictures",
  {
    template: "confirm",
    title: "Should I add tasks from your pictures without asking?",
    line: "You kept the last ones as I found them.",
    yes_label: "Add them, and tell me",
    no_label: "Keep asking me",
  },
  {
    kind: "trust.offer",
    beside: { kind: "allow", does: "add tasks from your pictures", space: "Work", yeses: 5 },
  },
);

const aside = () => within(screen.getByRole("complementary"));

describe.each([
  ["a computer", false],
  ["a phone", true],
])("the cards of what Jess learned, on %s", (_, phone) => {
  const open = () => {
    if (phone)
      vi.stubGlobal("matchMedia", () => ({
        matches: true,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }));
  };

  it("suggest a label with the tasks that would get it, and take a no", async () => {
    open();
    const { state } = fakeJess([GARDEN]);
    renderAt("/inbox");
    await screen.findByRole("heading", { name: "What would get it" });

    expect(
      aside()
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Prune the roses", "Order seeds", "Fix the hose"]);
    expect(screen.getByText("3 tasks would get it")).toBeInTheDocument();
    tap(/^No label for this/);

    await waitFor(() => {
      expect(state.posted.map(({ id, body }) => [id, body.answer])).toEqual([
        ["garden", { template: "confirm", confirmed: false }],
      ]);
    });
  });

  it("offer to stop asking, with where to take it back", async () => {
    open();
    const { state } = fakeJess([PICTURES]);
    renderAt("/inbox");
    await screen.findByRole("heading", { name: "What changes" });

    expect(
      aside().getByText("I add tasks from your pictures in Work, and tell you after"),
    ).toBeInTheDocument();
    expect(aside().getByRole("link")).toHaveAttribute("href", "/settings/what-i-can-do-alone");
    tap(/^Add them, and tell me/);

    await waitFor(() => {
      expect(state.posted.map(({ id, body }) => [id, body.answer])).toEqual([
        ["pictures", { template: "confirm", confirmed: true }],
      ]);
    });
  });
});
