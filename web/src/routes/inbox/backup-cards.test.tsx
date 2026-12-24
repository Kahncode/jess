import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { backups, bucket } from "@/test/fake-backups";
import { card, fakeJess } from "@/test/fake-jess";
import type { Sent } from "@/test/fakes";
import { inboxTests, press, tap } from "@/test/inbox";

const FAILED = card(
  "failed",
  {
    template: "choose",
    title: "Backups to your bucket failed twice",
    line: "The bucket refuses my key since 11:00. Backups on this server go on.",
    options: [
      { key: "try_now", label: "Try it now", suggested: false },
      { key: "replace_key", label: "Replace the key", suggested: false },
    ],
  },
  {
    kind: "runs.failed",
    matter_key: "runs.failed:backups.off_site:0123456789abcdef",
    beside: {
      kind: "failure",
      since: "2026-12-17T11:00:00Z",
      tries: 2,
      last_at: "2026-12-17T12:00:00Z",
      next_at: "2026-12-17T15:00:00Z",
      last_worked_at: "2026-12-17T10:00:00Z",
      work: "The bucket refuses my key\nPUT jess-backups/jess/db/1 403 AccessDenied",
    },
  },
);
const NEAR = {
  kind: "cleanup" as const,
  size_bytes: 4_600_000_000,
  limit_gb: 5,
  ask_again_bytes: 5_000_000_000,
  weekly_bytes: 90_000_000,
  months: 1,
};
const OLD = card(
  "old",
  {
    template: "approve",
    title: "Delete old backups",
    facts: [{ label: "Bucket", value: "jess-backups" }],
    warning: null,
    yes_label: "Delete them",
    no_label: "Don't delete",
  },
  {
    kind: "backups.delete_old",
    expires_at: "2027-12-17T12:00:00Z",
    beside: NEAR,
  },
);

inboxTests();

const icon = (name: RegExp) =>
  screen.getByRole("button", { name }).querySelector("use")?.getAttribute("href")?.split("#")[1];

it("shows what a failed backup means, and Replace the key opens the setup without closing the card", async () => {
  const { state } = fakeJess([FAILED], {
    "GET /api/backups": () =>
      Response.json(backups({ bucket: bucket(), off_site_every_minutes: 60 })),
  });
  const { router } = renderAt("/inbox");

  const aside = await screen.findByRole("complementary");
  expect(await within(aside).findByText(/, then every hour$/)).toBeInTheDocument();
  expect(within(aside).getByText("Last one there")).toBeInTheDocument();
  expect(screen.getByText(/^Last one today /)).toBeInTheDocument();
  expect([icon(/Try it now/), icon(/Replace the key/)]).toEqual(["run", "plug"]);

  tap(/Replace the key/);
  await waitFor(() => {
    expect(router.state.location.href).toBe("/settings/backups?open=bucket");
  });
  expect(state.posted).toEqual([]);
});

it("says why a restore test failed, and See your backups opens them without closing the card", async () => {
  const failed = card(
    "tested",
    {
      template: "choose",
      title: "I can't restore the backup in your bucket",
      line: "If the server were lost now, your bucket might not bring everything back.",
      options: [
        { key: "see_backups", label: "See your backups", suggested: false },
        { key: "leave", label: "Leave it until the next test", suggested: false },
      ],
    },
    {
      kind: "backups.restore_test",
      matter_key: "backups.restore_test",
      beside: {
        kind: "failure",
        since: "2026-12-01T05:00:00Z",
        tries: 1,
        last_at: "2026-12-01T05:00:00Z",
        next_at: null,
        last_worked_at: null,
        work: "a change is missing",
      },
    },
  );
  const { state } = fakeJess([failed], {
    "GET /api/backups": () => Response.json(backups({ bucket: bucket() })),
  });
  const { router } = renderAt("/inbox");

  const aside = await screen.findByRole("complementary");
  expect(aside).toHaveTextContent(/Next tryOn the 1st of the month/);
  expect(within(aside).getByText("a change is missing")).toBeInTheDocument();
  tap(/See your backups/);
  await waitFor(() => {
    expect(router.state.location.href).toBe("/settings/backups");
  });
  expect(state.posted).toEqual([]);
});

it("asks before deleting old backups, and Change it asks Jess to keep more", async () => {
  let sent: unknown;
  const { state } = fakeJess([OLD], {
    "POST /api/backups/cleanup/*/keep": (_url: URL, given: Sent) => {
      sent = given.body;
      state.open = [{ ...OLD, version: 2, beside: { ...NEAR, months: 6 } }];
      return Response.json({ change_set_id: "c", summary: "Asked again", value: null });
    },
  });
  renderAt("/inbox");

  expect(await screen.findByText(/keep everything and ask again at 5 GB\.$/)).toBeInTheDocument();
  expect(screen.getByText("4.6 GB of 5 GB")).toBeInTheDocument();
  press("e");
  tap("6 months");
  tap("Change it");
  await waitFor(() => {
    expect(sent).toEqual({ version: 1, months: 6 });
  });
  expect(state.posted).toEqual([]);
  expect(await screen.findByText(/keeps 6 months\. Nothing is deleted yet/)).toBeInTheDocument();
});
