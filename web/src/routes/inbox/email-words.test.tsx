// Beside an approval about emails: the words a meeting was agreed in, and how a reply was written (features §14).

import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests } from "@/test/inbox";

inboxTests();

interface Beside {
  email_id?: string;
  meeting?: Schemas["MeetingChecked"];
  message?: { draft_id: string; text: string };
}
const approval = (id: string, title: string, beside: Beside) => {
  const of = { to: ["ada@example.org"], cc: [], bcc: [], files: [] };
  return card(
    id,
    {
      template: "approve",
      title,
      facts: [{ label: "Invites", value: "ada@example.org" }],
      warning: null,
      yes_label: "Yes, do it",
      no_label: "Don't",
    },
    {
      kind: "effects.approve",
      beside: {
        kind: "effect",
        action: beside.message ? "mail.send" : "calendar.create",
        asked: null,
        email_id: beside.email_id ?? null,
        meeting: beside.meeting ?? null,
        message: beside.message ? { ...of, ...beside.message } : null,
      },
    },
  );
};

const EMAIL = {
  sender: "ada@example.org",
  sender_name: "Ada",
  subject: "The visit",
  at: "2026-12-17T09:20:00Z",
  yours: false,
  text: "Thursday <img src=x onerror=alert(1)> is perfect.",
  cut: false,
  link: "https://mail.google.com/mail/#all/t1",
};
const aside = async () => within(await screen.findByRole("complementary"));

it("shows the words a meeting was agreed in as text, with whose they are", async () => {
  fakeJess([approval("visit", "Create this event and invite", { email_id: "e1" })], {
    "GET /api/mail/emails/e1": () => Response.json(EMAIL),
  });
  renderAt("/inbox?open=visit");
  const beside = await aside();
  const words = (await beside.findByText(EMAIL.text)).closest("figure");
  expect(words).toHaveTextContent(/^Ada, today \d\d:20/);
  expect(words?.querySelector("img")).toBeNull();
  expect(beside.getByRole("link", { name: "Open the email" })).toHaveAttribute("href", EMAIL.link);
  // What you approve is the event alone: the approval holds none of their words
  expect(screen.getByRole("region", { name: /^Approval/ })).not.toHaveTextContent("Thursday");
});

it("says what was checked of the meeting, and that a long email goes on", async () => {
  const meeting = { free: false, minutes: 60, length_from: "usual" } as const;
  fakeJess([approval("visit", "Create this event and invite", { email_id: "e1", meeting })], {
    "GET /api/mail/emails/e1": () => Response.json({ ...EMAIL, cut: true }),
  });
  renderAt("/inbox?open=visit");
  const beside = await aside();
  expect(beside.getByText("Your calendar").nextSibling).toHaveTextContent(/^Something else is on/);
  expect(beside.getByText("Length").nextSibling).toHaveTextContent(/^1 h, as your last meetings/);
  expect(await beside.findByText(/There is more of it in your mailbox/)).toBeInTheDocument();
});

it("still opens the approval when the email can't be read", async () => {
  fakeJess([approval("visit", "Create this event and invite", { email_id: "e1" })], {
    "GET /api/mail/emails/e1": () => Response.json({ error: "mail_unread" }, { status: 409 }),
  });
  renderAt("/inbox?open=visit");
  expect(await (await aside()).findByText(/^I can't read the email now/)).toBeInTheDocument();
});

it("leads from a reply to how you write", async () => {
  fakeJess([approval("reply", "Send this reply", { message: { draft_id: "d1", text: "Hi Ada" } })]);
  renderAt("/inbox?open=reply");
  const link = (await aside()).getByRole("link", { name: "How you write" });
  expect(link).toHaveAttribute("href", "/settings/how-you-write");
});
