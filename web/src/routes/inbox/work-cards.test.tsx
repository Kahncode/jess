import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const TASK: Schemas["WorkTask"] = {
  item_id: "t1",
  title: "Renew the car insurance",
  owner: "you",
  due: "2027-01-14",
  space: "Personal",
};
const OFFER = card(
  "offer",
  {
    template: "choose",
    title: "Should I compare insurers?",
    line: null,
    options: [
      { key: "do", label: "Do it", suggested: true },
      { key: "mine", label: "I'll do it myself", suggested: false },
    ],
    tick: "Don't ask again to compare offers, in Personal",
  },
  {
    kind: "work.offer",
    beside: { kind: "offer", task: TASK, does: "compare insurers", asks_before: "sign anything" },
  },
);

const aside = () => within(screen.getByRole("complementary"));

it.each([
  ["with the suggested answer", /^Do it/, { option: "do", dont_ask_again: true }],
  ["with no other", /^I'll do it myself/, { option: "mine" }],
])("allows what the tick says %s", async (_, pressed, answer) => {
  const { state } = fakeJess([OFFER]);
  renderAt("/inbox");
  const tick = await screen.findByRole("checkbox", { name: /^Don't ask again to compare offers/ });
  expect(tick).not.toBeChecked();
  expect(aside().getByText("Compare insurers")).toBeInTheDocument();
  expect(aside().getByText("Sign anything")).toBeInTheDocument();

  fireEvent.click(tick);
  tap(pressed);
  await waitFor(() => {
    expect(state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "choose", ...answer },
    ]);
  });
});

it("shows what work found as its table, the task it is on, and how it got there", async () => {
  const took = {
    tools: [
      { tool: "web_open", status: "done", said: "read 9 pages" },
      { tool: "web_open", status: "refused", said: "page_unread" },
    ],
    seconds: 360,
    cost: 0.18,
  } satisfies Schemas["WorkTook"];
  const found = "| | Yours | First |\n|---|---|---|\n| A year | 612 | 480 |";
  fakeJess([
    card("ready", OFFER.payload, {
      kind: "runs.choose",
      beside: { kind: "work", task: TASK, state: "ready", found, took },
    }),
  ]);
  renderAt("/inbox");
  await screen.findByRole("heading", { name: "What I found" });
  expect(aside().getByRole("table")).toHaveTextContent("480");
  expect(aside().getByRole("link", { name: TASK.title })).toHaveAttribute("href", "/projects/t1");
  const how = aside().getByText("Show work").closest("details");
  expect(how).toHaveTextContent("read 9 pages · Couldn't read a page · 6 minutes");
});

it("offers to stop asking with your last answers, and where to take it back", async () => {
  fakeJess([
    card(
      "allow",
      {
        template: "confirm",
        title: "Should I compare offers without asking?",
        line: null,
        yes_label: "Do it, and tell me",
        no_label: "Keep asking me",
      },
      {
        kind: "work.allow",
        beside: {
          kind: "allow",
          does: "compare offers",
          space: "Personal",
          yeses: 5,
          answers: [{ title: "Boiler quotes", at: "2026-12-02T09:00:00Z" }],
        },
      },
    ),
  ]);
  renderAt("/inbox");
  await screen.findByRole("heading", { name: "Your last answers" });
  expect(aside().getByText("Boiler quotes")).toBeInTheDocument();
  expect(aside().getByText(/^Yes, /)).toBeInTheDocument();
  expect(aside().getByRole("link")).toHaveAttribute("href", "/settings/what-i-can-do-alone");
});
