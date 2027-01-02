import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { FAILURE, inboxTests } from "@/test/inbox";

inboxTests();

const options = (...labels: [string, string][]): Schemas["ChoosePayload"]["options"] =>
  labels.map(([key, label]) => ({ key, label, suggested: false }));

const LATE = card(
  "late",
  {
    template: "choose",
    title: "Call the bank about the rate",
    line: "You asked for 12:30. I was offline until 13:05.",
    options: options(["done", "Done"], ["in_an_hour", "In an hour"], ["tomorrow", "Tomorrow"]),
  },
  {
    kind: "reminders.due",
    decide_by: "2026-12-17T12:30:00Z",
    beside: {
      kind: "reminder",
      item_id: "bank",
      project: null,
      estimate_min: 20,
      planned_min: null,
      set_at: "2026-12-14T09:00:00Z",
      due_at: "2026-12-17T12:30:00Z",
      late_until: "2026-12-17T13:05:00Z",
    },
  },
);
const MISSED = card(
  "missed",
  {
    template: "choose",
    title: "Missed 2 things while I was offline",
    line: "From 07:00 to 09:00.",
    options: options(["run_now", "Run them now"], ["skip", "Skip them"]),
  },
  {
    kind: "runs.missed",
    expires_at: "2026-12-17T12:45:00Z",
    beside: {
      kind: "missed",
      things: [
        { name: "The morning brief", due_at: "2026-12-17T07:00:00Z" },
        { name: "The invoice check", due_at: "2026-12-17T09:00:00Z" },
      ],
      late_reminders: ["2026-12-17T08:30:00Z"],
    },
  },
);

const open = (name: RegExp) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

describe("the time engine's cards", () => {
  it("show what sits beside each: the task and why it is late, what was missed, what happened", async () => {
    fakeJess([LATE, MISSED, FAILURE]);
    renderAt("/inbox");

    expect(await screen.findByRole("heading", { name: "Why it is late" })).toBeInTheDocument();
    expect(screen.getByText(/^You asked for today /)).toBeInTheDocument();
    expect(screen.getByText("20 min")).toBeInTheDocument();
    expect(screen.getByText(/^Until /)).toBeInTheDocument();
    expect(screen.getByText(/^For .+\. I was offline$/)).toBeInTheDocument();

    open(/Missed 2 things/);
    expect(await screen.findByRole("heading", { name: "What was missed" })).toBeInTheDocument();
    expect(screen.getAllByText(/^The morning brief/)).not.toHaveLength(0);
    expect(screen.getByText(/came when I was back/)).toBeInTheDocument();
    expect(screen.getByText(/^No answer means I skip them, at /)).toBeInTheDocument();

    open(/The invoice check failed twice/);
    expect(await screen.findByRole("heading", { name: "What happened" })).toBeInTheDocument();
    expect(screen.getByText(/^2 times, last at /)).toBeInTheDocument();
    expect(screen.getByText("Show work")).toBeInTheDocument();
    expect(screen.getByText(/mail folder "Invoices" not found/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Stop reminding me/ })).toBeInTheDocument();
  });
});
