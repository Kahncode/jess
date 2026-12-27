import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const NUMBERS = card(
  "numbers",
  {
    template: "choose",
    title: '"Check the numbers together" doesn\'t fit before Monday',
    line: "The only time left is today 18:30.",
    options: [
      { key: "allow_exception", label: "Allow today 18:30, this once", suggested: false },
      { key: "next_week", label: "Do it late, next week", suggested: false },
      { key: "drop", label: "Drop it", suggested: false },
    ],
  },
  {
    kind: "plan.no_fit",
    decide_by: "2026-12-17T17:00:00Z",
    beside: {
      kind: "no_fit",
      item_id: "numbers",
      due: "2026-12-21",
      minutes: 60,
      after: [{ title: "Write the quote", starts_at: "2026-12-17T09:30:00Z" }],
      project: "Contoso quote",
      days: [
        { day: "2026-12-17", free_minutes: 40, away: false },
        { day: "2026-12-18", free_minutes: 0, away: true },
      ],
      exception_at: "2026-12-17T17:30:00Z",
      outside: ["Work hours"],
    },
  },
);

const IN_THE_WAY = card(
  "quotes",
  {
    template: "choose",
    title: 'What is in the way of "Compare the quotes"?',
    line: "It had a time three times.",
    options: [
      { key: "first_step", label: "The first step is unclear", suggested: false },
      { key: "avoiding", label: "I'm avoiding it", suggested: false },
      { key: "something_else", label: "Something else takes over", suggested: false },
    ],
  },
  {
    kind: "plan.in_the_way",
    beside: {
      kind: "put_off",
      item_id: "quotes",
      times: [
        { starts_at: "2026-12-14T09:00:00Z", event_there: true },
        { starts_at: "2026-12-15T09:00:00Z", event_there: false },
      ],
    },
  },
);

describe("the cards about the plan", () => {
  it("show the task that doesn't fit, and why the days until then are full", async () => {
    fakeJess([NUMBERS]);
    renderAt("/inbox");

    expect(await screen.findByRole("heading", { name: "Why it is full" })).toBeInTheDocument();
    expect(screen.getByText("Fits only outside work hours")).toBeInTheDocument();
    expect(screen.getByText(/^Write the quote, /)).toBeInTheDocument();
    expect(
      screen.getByText('Today has 40 min left after "Write the quote", and you are off tomorrow.'),
    ).toBeInTheDocument();
  });

  it("stay, with what is free now, after an answer that came too late", async () => {
    const jess = fakeJess([NUMBERS]);
    const said = "That time was taken meanwhile. The card shows what is free now.";
    const now = {
      ...NUMBERS,
      version: 2,
      payload: { ...NUMBERS.payload, title: "Now it fits today 19:30" },
    };
    jess.state.late.numbers = { current: now, summary: said };
    renderAt("/inbox");
    await screen.findByRole("heading", { name: "Why it is full" });

    tap(/^Allow today 18:30/);

    expect(await screen.findByText(said)).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Now it fits today 19:30" }),
    ).toBeInTheDocument();
  });

  it("ask what is in the way, with the times it had, and go on in a chat", async () => {
    const jess = fakeJess([IN_THE_WAY]);
    jess.state.chats.quotes = "c1";
    const { router } = renderAt("/inbox");
    expect(await screen.findByText("Planned, something else was there")).toBeInTheDocument();
    expect(screen.getByText("Planned, not done")).toBeInTheDocument();

    tap(/^I'm avoiding it/);

    await waitFor(() => {
      expect(router.state.location.search).toEqual({ open: "c1" });
    });
    expect(router.state.location.pathname).toBe("/chats");
  });
});
