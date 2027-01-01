import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";

inboxTests();

const CHANGE = card(
  "change",
  {
    template: "confirm",
    title: "Use a change to “Write a quote”?",
    line: "I learned this from someone else's words, so I ask first.",
    yes_label: "Use it",
    no_label: "Drop it",
  },
  {
    kind: "library.change",
    beside: {
      kind: "change",
      draft_id: "d1",
      learned: "skill",
      names: ["write-a-quote"],
      why: '<img src="x"> Marta wrote that prices without tax confuse **her**.',
      different: "",
      before: "Total: €4,800",
      after: "Total: €4,800, €5,760 with tax",
      from_outside: true,
      of_release: false,
    },
  },
);

it("shows what would be different, as text, and is answered as on its page", async () => {
  let passes = false;
  const jess = fakeJess([CHANGE], {
    "POST /api/library/drafts/d1/use": () => {
      if (!passes) return Response.json({ error: "checks_failed" }, { status: 422 });
      jess.state.open = [];
      return Response.json({ change_set_id: "c1", summary: "Changed it", value: null });
    },
  });
  renderAt("/inbox");
  const aside = within(await screen.findByRole("complementary"));
  expect(aside.getByText("Total: €4,800, €5,760 with tax")).toBeInTheDocument();
  expect(aside.getByRole("link", { name: "Write a quote" })).toHaveAttribute(
    "href",
    expect.stringContaining("/brain?open=skills"),
  );
  const why = screen.getByText(/Marta wrote/);
  expect(why).toHaveTextContent(
    '<img src="x"> Marta wrote that prices without tax confuse **her**.',
  );

  tap(/^Use it/);
  expect(await screen.findByRole("alert")).toHaveTextContent("It doesn't pass its checks");
  passes = true;
  tap(/^Use it/);
  await waitFor(() => {
    expect(screen.queryByRole("complementary")).toBeNull();
  });
  expect(jess.state.posted).toEqual([]);
});
