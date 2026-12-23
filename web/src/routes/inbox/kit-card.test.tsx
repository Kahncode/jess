import { fireEvent, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { kit, KIT_CODE, kitAnswers } from "@/test/fake-kit";
import { inboxTests, LISBON, tap } from "@/test/inbox";

const KIT = card(
  "kit",
  {
    template: "fill_in",
    title: "Save your recovery kit",
    line: "Without it, your saved connections and keys can't be restored if the server is lost.",
    field: { label: "Check code", kind: "text", unit: null },
  },
  { kind: "recovery_kit.save" },
);

inboxTests();

it("keeps the kit's card until the right code is typed, then opens the next one", async () => {
  const { state } = fakeJess(
    [KIT, LISBON],
    kitAnswers({ kit: kit() }, () => {
      state.open = [LISBON];
    }),
  );
  renderAt("/inbox");

  const code = await screen.findByRole("textbox", { name: "Check code" });
  expect(screen.getByText("sudo jess recovery-kit")).toBeInTheDocument();
  fireEvent.change(code, { target: { value: "OLDKIT" } });
  tap("Check the code");
  expect(await screen.findByText(/isn't the code of your current kit/)).toBeInTheDocument();
  expect(code).toBeInTheDocument();

  fireEvent.change(code, { target: { value: ` ${KIT_CODE} ` } });
  tap("Check the code");
  expect(await screen.findByText("Kit version 3 is saved")).toBeInTheDocument();
  await waitFor(() => {
    expect(screen.queryByRole("textbox", { name: "Check code" })).not.toBeInTheDocument();
  });
  expect(screen.getByRole("button", { name: /Plan in Lisbon time/ })).toBeInTheDocument();
  // Through the kit's own route: the card itself takes no answer
  expect(state.posted).toEqual([]);
});
