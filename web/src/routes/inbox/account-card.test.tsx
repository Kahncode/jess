import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests } from "@/test/inbox";

vi.mock("@/lib/leaving", async (original) => ({
  ...(await original<typeof import("@/lib/leaving")>()),
  leaveFor: vi.fn(),
}));

inboxTests();

const BESIDE: Schemas["ConnectionBeside"] = {
  kind: "connection",
  connection_id: "home",
  name: "Google, personal account",
  address: "robin@home.example",
  account: "personal",
  problem: "sign_in_ended",
  since: "2026-12-17T08:12:00Z",
  ends_at: null,
  last_read_at: "2026-12-17T08:10:00Z",
  working: ["Google, work account"],
};
const options = (...labels: [string, string][]) =>
  labels.map(([key, label]) => ({ key, label, suggested: false }));
const ENDED = card(
  "ended",
  {
    template: "choose",
    title: "I can't read your personal calendars",
    line: "I've stopped planning.",
    options: options(["reconnect", "Reconnect"], ["open", "Open Connections"]),
  },
  {
    kind: "connections.ended",
    matter_key: "connections.ended:home",
    decide_by: "2026-12-17T08:12:00Z",
    beside: BESIDE,
  },
);
const EXPIRING = card(
  "expiring",
  {
    template: "choose",
    title: "Google, personal account stops working on Fri 18/12",
    line: null,
    options: options(["renew", "Reconnect"], ["leave", "Leave it"]),
  },
  {
    kind: "secrets.expiring",
    matter_key: "secrets.expiring:t",
    beside: { ...BESIDE, problem: null, since: null, ends_at: "2026-12-18T08:00:00Z" },
  },
);

it("says what an ended sign-in stops, and what still works", async () => {
  fakeJess([ENDED]);
  renderAt("/inbox");

  expect(
    await screen.findByText(/^Google ended the sign-in today at .*Nothing is lost/),
  ).toBeVisible();
  expect(screen.getByText("Planning has stopped")).toBeInTheDocument();
  expect(
    screen.getByText("Your work account, reminders and everything you add yourself."),
  ).toBeInTheDocument();
});

it.each([
  ["ended", ENDED],
  ["about to end", EXPIRING],
])("Reconnect on a sign-in %s goes to Google, and answers nothing", async (_, shown) => {
  vi.mocked(leaveFor).mockClear();
  const { state } = fakeJess([shown], {
    "POST /api/connections/home/sign-in": () =>
      Response.json({ address: "https://accounts.google.com/x", seconds: 600 }),
  });
  renderAt("/inbox");
  fireEvent.click(await screen.findByRole("button", { name: /^Reconnect/ }));

  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith("https://accounts.google.com/x", null);
  });
  expect(state.posted).toEqual([]);
  expect(screen.getByRole("heading", { name: shown.payload.title })).toBeInTheDocument();
});
