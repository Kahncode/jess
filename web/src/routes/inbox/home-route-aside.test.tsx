import { screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

const HOME = card(
  "home",
  {
    template: "choose",
    title: "Let me browse from your home?",
    line: "3 of 5 sites refused me today, because I come from a server.",
    options: [
      { key: "set_up", label: "Set it up", suggested: false },
      { key: "stay", label: "No, stay on the server", suggested: false },
    ],
  },
  {
    kind: "home_route.suggest",
    beside: { kind: "home_route" },
  },
);

inboxTests();

it("says what changes when I browse from your home, and opens its guide", async () => {
  fakeJess([HOME]);
  const { router } = renderAt("/inbox");
  expect(await screen.findByText("About 5 minutes. No rush")).toBeInTheDocument();
  expect(screen.getByRole("complementary")).toHaveTextContent(
    "Your home networkI see nothing of it",
  );
  tap(/Set it up/);
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/settings/home-route");
  });
});
