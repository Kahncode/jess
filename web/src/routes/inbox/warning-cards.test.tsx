// An approval whose address doesn't fit the person (daily-1-warnings.js, D133): what each button answers, that no key
// says yes, and what is beside it.

import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, keysShown, press, tap } from "@/test/inbox";

inboxTests();

const RECIPIENT: Schemas["RecipientBeside"] = {
  person: "Paul Berg",
  company: "Contoso",
  name_fits: true,
  company_fits: false,
  gets_mail: null,
  registered_on: null,
  warned: true,
  has_usual: false,
  claimed_by: null,
  first_email_at: null,
  usual_emails: 0,
  usual_since: null,
};

const USUAL = "Send to the usual address";
const warned = (usual: string | null, recipient: Partial<Schemas["RecipientBeside"]> = {}) =>
  card(
    "contract",
    {
      template: "approve",
      title: "Send this email",
      facts: [{ label: "Subject", value: "The signed contract" }],
      warning: null,
      large_warning: {
        wrong: "This may not be Paul Berg",
        compare: [
          {
            label: "This email goes to",
            value: [
              { text: "paul@", differs: false },
              { text: "freemail.example", differs: true },
            ],
          },
        ],
        why: "It's a free mailbox.",
        usual_label: usual,
      },
      // The API never sends one beside a warning: the card doesn't count on it
      tick: "Don't ask again to email paul@freemail.example",
      yes_label: "Send it anyway",
      no_label: "Don't send",
    },
    {
      kind: "effects.approve",
      beside: {
        kind: "effect",
        action: "tests.move",
        asked: null,
        recipient: { ...RECIPIENT, ...recipient },
      },
    },
  );

const frame = () =>
  screen.findByRole("region", { name: "Approval: This may not be Paul Berg. Send this email" });
const labels = (within_: HTMLElement) =>
  within(within_)
    .getAllByRole("button")
    .map(
      (button) => button.querySelector("kbd")?.previousSibling?.textContent ?? button.textContent,
    );

it.each([
  [USUAL, USUAL, { approved: true, to_usual: true }],
  [USUAL, "Send it anyway", { approved: true }],
  [null, "Send it anyway", { approved: true }],
  [null, "Don't send", { approved: false }],
])("with %s first, answers %s", async (usual, label, expected) => {
  const jess = fakeJess([warned(usual)]);
  renderAt("/inbox");
  const shown = await frame();
  expect(labels(shown)).toEqual(
    usual ? [usual, "Send it anyway", "Don't send"] : ["Don't send", "Send it anyway"],
  );
  expect(shown.querySelector(".primary")).toBeNull();
  expect(within(shown).queryByRole("checkbox")).toBeNull();
  tap(new RegExp(`^${label}`));
  await waitFor(() => {
    expect(jess.state.posted.map(({ body }) => body.answer)).toEqual([
      { template: "approve", ...expected },
    ]);
  });
});

it.each([USUAL, null])("has a key for no alone, with %s", async (usual) => {
  const jess = fakeJess([warned(usual)]);
  renderAt("/inbox");
  await frame();
  expect(keysShown()).toEqual(["n"]);
  for (const key of ["y", "e", "1", "2", "3"]) press(key);
  expect(document.querySelector(".inbox-scroll [data-answering]")).toBeNull();
  expect(screen.queryByRole("textbox", { name: "What should change?" })).toBeNull();
  press("n");
  expect(await screen.findByText("Answered contract")).toBeInTheDocument();
  expect(jess.state.posted.map(({ body }) => body.answer)).toEqual([
    { template: "approve", approved: false },
  ]);
});

const beside = () => document.querySelector(".inbox-aside");

it("says what was checked and what couldn't be, also with no message of yours", async () => {
  fakeJess([warned(null)]);
  renderAt("/inbox");
  await frame();
  expect(beside()).toHaveTextContent(
    "Ask Paul Berg another way, by phone or through someone you know at Contoso.",
  );
  expect([...document.querySelectorAll(".inbox-aside dd")].map((dd) => dd.textContent)).toEqual([
    "Fits Paul Berg",
    "Doesn't fit Contoso",
    "Couldn't check",
    "Couldn't check",
  ]);
  expect(document.querySelector(".inbox-row")).toHaveTextContent("This may not be Paul Berg");
});

it.each([
  ["2015-06-01", "11 years"],
  ["2026-09-17", "3 months"],
  ["2026-11-18", "29 days"],
  ["2026-12-16", "1 day"],
])("gives the age of a domain registered on %s", async (registered_on, age) => {
  fakeJess([warned(null, { registered_on })]);
  renderAt("/inbox");
  await frame();
  expect(beside()).toHaveTextContent(`Age of the domain${age}`);
});

it("says where the address comes from when you know another one", async () => {
  fakeJess([
    warned(USUAL, {
      has_usual: true,
      first_email_at: "2026-12-17T09:41:00Z",
      usual_emails: 14,
      usual_since: "2026-03-10T09:00:00Z",
    }),
  ]);
  renderAt("/inbox");
  await frame();
  expect(beside()).toHaveTextContent(
    /The new oneAn email received today at .*The usual one14 emails since March$/,
  );
  expect(beside()).not.toHaveTextContent("What I checked");
});
