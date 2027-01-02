import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const NAME = "<b>Cedar</b> Large 2";
const yours = {
  place: "openrouter" as const,
  model: "cedar/large",
  name: "Cedar Large",
  score: 52,
  read_per_million: 3,
  written_per_million: 15,
  last_month: 9.2,
};
const other = {
  place: "openrouter" as const,
  model: "cedar/large-2",
  name: NAME,
  score: 58,
  read_per_million: 2.25,
  written_per_million: 11.25,
  last_month: 6.7,
};
const options = [
  { key: "use", label: `Use ${NAME}`, suggested: false },
  { key: "keep", label: "Keep Cedar Large", suggested: false },
];
const BETTER = card(
  "better",
  {
    template: "choose",
    title: `Use ${NAME} as your main model?`,
    line: "It scores higher than yours in public tests and costs less.",
    options,
  },
  {
    kind: "models.better",
    beside: { kind: "model", slot: "main", yours, other, better: true, costs_less: true },
  },
);
const ENDING = card(
  "ending",
  {
    template: "choose",
    title: "Use Cedar Find Large for the brain's search?",
    line: "The one you use ends on Sun 31/01.",
    options,
  },
  {
    kind: "models.ending",
    decide_by: "2027-01-30T18:00:00Z",
    beside: {
      kind: "model",
      slot: "embeddings",
      yours: {
        place: "openrouter",
        model: "cedar/find",
        name: "Cedar Find",
        read_per_million: 0.015,
      },
      other: {
        place: "openrouter",
        model: "cedar/find-large",
        name: "Cedar Find Large",
        read_per_million: 0.09,
      },
      better: false,
      costs_less: false,
      ends_on: "2027-01-31",
    },
  },
);

const table = () =>
  within(screen.getByRole("table"))
    .getAllByRole("row")
    .map((row) => [...row.children].map((cell) => cell.textContent));

describe.each([
  ["a computer", false],
  ["a phone", true],
])("a card about a model, on %s", (_, phone) => {
  const open = () => {
    if (phone)
      vi.stubGlobal("matchMedia", () => ({
        matches: true,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }));
  };

  it("compares the two side by side, with a name that is only text, and takes the answer", async () => {
    open();
    const { state } = fakeJess([BETTER]);
    const { container } = renderAt("/inbox");
    await screen.findByRole("heading", { name: "Side by side" });

    expect(table()).toEqual([
      ["", "Cedar Large, yours", NAME],
      ["Public test score", "52", "58"],
      ["A million words read", "$4", "$3"],
      ["Written", "$20", "$15"],
      ["Your last month", "$9.20", "About $6.70"],
    ]);
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("Change your main model?")).toBeInTheDocument();
    expect(screen.getByText("Better, and $3 less a month")).toBeInTheDocument();
    expect(screen.getByText("No rush. I look once a month")).toBeInTheDocument();
    tap(/^Keep Cedar Large/);

    await waitFor(() => {
      expect(state.posted.map(({ id, body }) => [id, body.answer])).toEqual([
        ["better", { template: "choose", option: "keep" }],
      ]);
    });
  });

  it("says when yours ends, with only what is known of either", async () => {
    open();
    fakeJess([ENDING]);
    renderAt("/inbox");
    await screen.findByRole("heading", { name: "Side by side" });

    expect(table()).toEqual([
      ["", "Cedar Find, yours", "Cedar Find Large"],
      ["A million words read", "$0.02", "$0.12"],
    ]);
    expect(screen.getByText("Your model for brain search ends soon")).toBeInTheDocument();
    expect(screen.getByText(/^Decide by /)).toBeInTheDocument();
  });
});
