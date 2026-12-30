import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const ADDED = card(
  "added",
  {
    template: "confirm",
    title: "Keep what Claude Code added to Work?",
    line: null,
    yes_label: "Keep",
    no_label: "Leave out",
  },
  {
    kind: "agents.added",
    beside: {
      kind: "agent",
      key_id: "k1",
      name: "Claude Code",
      items: [
        { id: "t1", title: "Renew the certificate" },
        { id: "t2", title: "**Pay** <b>now</b>" },
      ],
    },
  },
);

it.each([
  [
    "keeps what an agent added, less what you skip",
    /^Keep 1/,
    { confirmed: true, left_out: ["t2"] },
  ],
  ["leaves all of it out", /^Leave out/, { confirmed: false }],
])("%s", async (_, press, answer) => {
  const { state } = fakeJess([ADDED]);
  renderAt("/inbox");

  // An agent's words are text, never made into anything
  fireEvent.click(await screen.findByRole("button", { name: "Skip **Pay** <b>now</b>" }));
  expect(screen.getByRole("link", { name: "Open Renew the certificate" })).toHaveAttribute(
    "href",
    "/projects/t1",
  );
  tap(press);

  await waitFor(() => {
    expect(state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "confirm", ...answer },
    ]);
  });
});
