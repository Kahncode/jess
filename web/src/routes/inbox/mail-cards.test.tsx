// The mail cards (daily-1-mail.js): what each answers, a text changed in its place, and that an email is only ever text.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess, setOnline } from "@/test/fake-jess";
import { FakeEventSource } from "@/test/fakes";
import { inboxTests, saved, tap } from "@/test/inbox";

inboxTests();

type Card = Schemas["DecisionView"];

const EVIL = '<img src="https://track.example/p.png" onerror="alert(1)">';
const RUNS = "[Click](javascript:alert(1)) <script>alert(2)</script>";
const EMAIL = {
  sender: "ada@example.com",
  sender_name: `Ada ${EVIL}`,
  subject: `The floor ${EVIL}`,
  at: "2026-12-17T08:52:00Z",
  yours: false,
  text: `Can you come on Monday? ${RUNS}`,
  cut: false,
  link: "javascript:alert(3)",
};
const READ = { "GET /api/mail/emails/e1": () => Response.json(EMAIL) };
const none = { asked: null, recipient: null, message: null };

const ASK = card(
  "ask",
  {
    template: "approve",
    title: "Write a reply",
    facts: [
      { label: "Account", value: "work@example.org" },
      { label: "To", value: "Ada Example" },
      { label: "Subject", value: `The floor ${EVIL}` },
    ],
    warning: null,
    tick: "Don't ask again to write a reply when someone expects one in Work",
    yes_label: "Write it",
    no_label: "No reply",
  },
  {
    kind: "effects.approve",
    beside: { ...none, kind: "effect", action: "mail.write_reply", email_id: "e1" },
  },
);

const message = (text: string) => ({
  draft_id: "d1",
  to: ["ada@example.com"],
  cc: [],
  bcc: [],
  subject: "Re: The floor",
  text,
  files: [],
  account: "work@example.org",
  person: null,
  link: "https://mail.google.com/mail/u/0/#all/1",
});
const reply = (text: string, version = 1): Card =>
  card(
    "reply",
    {
      template: "approve",
      title: "Reply to ada@example.com",
      facts: [
        { label: "From", value: "work@example.org" },
        { label: "To", value: "ada@example.com" },
        { label: "To", value: "tom@example.com" },
        { label: "Subject", value: "Re: The floor" },
      ],
      quoted: text,
      warning: null,
      yes_label: "Send it",
      no_label: "Don't send",
    },
    {
      kind: "effects.approve",
      version,
      beside: {
        ...none,
        kind: "effect",
        action: "mail.send",
        email_id: "e1",
        message: message(text),
      },
    },
  );

const draft = (link: string) =>
  card(
    "draft",
    {
      template: "confirm",
      title: "Your reply to ada@example.com is in Gmail",
      line: null,
      yes_label: "Keep it in Gmail",
      no_label: "No reply needed",
    },
    {
      kind: "mail.draft",
      beside: {
        kind: "message",
        message: { ...message(`Monday works. ${EVIL}`), link },
        asked: null,
        email_id: "e1",
      },
    },
  );
const WHATSAPP = (link: string | null) =>
  card(
    "tom",
    {
      template: "confirm",
      title: "Your message to Tom",
      line: null,
      yes_label: "I sent it",
      no_label: "Not needed",
    },
    {
      kind: "messages.hand_off",
      beside: {
        kind: "message",
        message: { ...message("Running late"), draft_id: null, to: [], link, person: "Tom" },
        asked: { chat_id: "c1", title: "Saturday", text: "Tell Tom", at: "2026-12-17T10:12:00Z" },
        email_id: null,
      },
    },
  );

const changed = () => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
  });
};
const frame = () => screen.getByRole("region", { name: "Approval: Send this email" });

/** Nothing of an email became an element of the page: no picture, no script, no link that runs. */
function expectOnlyText() {
  expect(document.querySelector("img[src^='http'], script[src], [onerror]")).toBeNull();
  for (const link of document.querySelectorAll("a[href]"))
    expect(link.getAttribute("href")).toMatch(/^(\/|https:)/);
}

describe("an email's words", () => {
  it("are only ever text, beside the card and outside the approval's frame", async () => {
    fakeJess([ASK, reply("Monday works.")], READ);
    renderAt("/inbox");
    expect(await screen.findByText(/Can you come on Monday\?/)).toHaveTextContent(RUNS);
    expect(screen.getAllByText(`The floor ${EVIL}`).length).toBeGreaterThan(0);
    expectOnlyText();
    // Its link isn't a page of the web
    expect(screen.queryByRole("link", { name: "Open in Gmail" })).toBeNull();

    tap(/^Reply to ada/);
    expect(await screen.findByRole("heading", { name: "What you answer" })).toBeInTheDocument();
    expect(within(frame()).getByText("Monday works.")).toBeInTheDocument();
    expect(within(frame()).getByText("tom@example.com")).toBeInTheDocument();
    expect(frame()).not.toHaveTextContent("Can you come");
    expectOnlyText();
  });

  it("says so when the mailbox can't be read, and the card still answers", async () => {
    const gone = () => Response.json({ error: "not_found" }, { status: 404 });
    const { state } = fakeJess([ASK], { "GET /api/mail/emails/e1": gone });
    renderAt("/inbox");
    expect(await screen.findByText(/isn't in your mailbox any more/)).toBeInTheDocument();
    tap(/^No, I'll answer it/);
    await waitFor(() => {
      expect(state.posted[0]?.body.answer).toEqual({ template: "approve", approved: false });
    });
  });
});

describe("Write a reply?", () => {
  it.each([
    [/^Yes, write it/, { template: "approve", approved: true }],
    [
      /^Yes, and always write replies/,
      { template: "approve", approved: true, dont_ask_again: true },
    ],
  ])("takes %s", async (name, answer) => {
    const { state } = fakeJess([ASK], READ);
    renderAt("/inbox");
    expect(
      await screen.findByRole("heading", { name: "Write a reply to Ada Example?" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /^Approval/ })).toBeNull();
    tap(name);
    await waitFor(() => {
      expect(state.posted.map(({ body }) => body.answer)).toEqual([answer]);
    });
  });
});

describe("a reply that is ready", () => {
  it("shows its new text in its place once changed, and sends that one", async () => {
    const asked: unknown[] = [];
    const jess = fakeJess([reply("Monday works.")], {
      ...READ,
      "POST /api/mail/drafts/d1/change": (_, { body }) => {
        asked.push(body);
        return Response.json({ chat_id: "c1" });
      },
    });
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Approval: Send this email" });
    tap(/^Change it/);
    fireEvent.change(screen.getByRole("textbox", { name: "What should change?" }), {
      target: { value: "Shorter" },
    });
    tap("Change it this way");
    expect(await screen.findByText(/I'm changing it/)).toBeInTheDocument();
    expect(asked).toEqual([{ change: "Shorter" }]);
    // Asking for a change answers nothing
    expect(jess.state.posted).toEqual([]);

    jess.state.open = [reply("Monday.", 2)];
    changed();
    expect(await screen.findByText("I changed it, here and in Gmail.")).toBeInTheDocument();
    expect(within(frame()).getByText("Monday.")).toBeInTheDocument();
    expect(within(frame()).queryByText("Monday works.")).toBeNull();
    // A card just drawn anew takes a press
    tap(/^Send it/);
    await waitFor(() => {
      expect(jess.state.posted.map(({ body }) => body.version)).toEqual([2]);
    });
  });

  it("shows an edit made in Gmail by itself, and claims no change of its own", async () => {
    const jess = fakeJess([reply("Monday works.")], READ);
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Approval: Send this email" });
    jess.state.open = [reply("Monday, at nine.", 2)];
    changed();
    expect(await screen.findByText("Monday, at nine.")).toBeInTheDocument();
    expect(screen.queryByText(/I changed it/)).toBeNull();
  });

  it("says what was refused, and keeps what you wrote", async () => {
    fakeJess([reply("Monday works.")], {
      ...READ,
      "POST /api/mail/drafts/d1/change": () =>
        Response.json({ error: "not_found" }, { status: 404 }),
    });
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Approval: Send this email" });
    tap(/^Change it/);
    const field = screen.getByRole("textbox", { name: "What should change?" });
    fireEvent.change(field, { target: { value: "Shorter" } });
    tap("Change it this way");
    expect(await screen.findByRole("alert")).toHaveTextContent("It was sent or deleted");
    expect(field).toHaveValue("Shorter");
  });

  it("answered offline while its draft changed, comes back with the new text and says so", async () => {
    const jess = fakeJess([reply("Monday works.")], READ);
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Approval: Send this email" });
    act(() => {
      setOnline(false);
    });
    tap(/^Send it/);
    await saved("Send it");
    const now = reply("Tuesday works.", 2);
    jess.state.open = [now];
    jess.state.refuse = { reply: { reason: "changed", current: now } };
    act(() => {
      setOnline(true);
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("This changed before your answer");
    expect(await screen.findByText("Tuesday works.")).toBeInTheDocument();
    expect(jess.state.posted).toHaveLength(1);
  });
});

describe("what you send yourself", () => {
  it("opens the draft in Gmail, which answers nothing, and takes No reply needed", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    const { state } = fakeJess([draft("https://mail.google.com/mail/u/0/#all/1")], READ);
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Your reply to ada@example.com is in Gmail" });
    expect(screen.queryByRole("region", { name: /^Approval/ })).toBeNull();
    expectOnlyText();
    tap(/^Open in Gmail/);
    expect(opened).toHaveBeenCalledWith(
      "https://mail.google.com/mail/u/0/#all/1",
      "_blank",
      "noopener,noreferrer",
    );
    expect(state.posted).toEqual([]);
    tap(/^No reply needed/);
    await waitFor(() => {
      expect(state.posted[0]?.body.answer).toEqual({ template: "confirm", confirmed: false });
    });
  });

  it("never opens a link that isn't a page of the web", async () => {
    fakeJess([draft("javascript:alert(1)")], READ);
    renderAt("/inbox");
    await screen.findByRole("region", { name: /is in Gmail$/ });
    expect(screen.queryByRole("button", { name: /^Open in Gmail/ })).toBeNull();
  });

  it("opens WhatsApp with the text, and that is the answer", async () => {
    const opened = vi.spyOn(window, "open").mockReturnValue(null);
    const { state } = fakeJess([WHATSAPP("https://wa.me/4400?text=Running%20late")]);
    renderAt("/inbox");
    await screen.findByRole("region", { name: "Your message to Tom is ready" });
    expect(screen.getByText("Tell Tom")).toBeInTheDocument();
    tap(/^Open in WhatsApp/);
    expect(opened).toHaveBeenCalledOnce();
    await waitFor(() => {
      expect(state.posted[0]?.body.answer).toEqual({ template: "confirm", confirmed: true });
    });
  });

  it("gives a message to copy when there is no number", async () => {
    fakeJess([WHATSAPP(null)]);
    renderAt("/inbox");
    expect(await screen.findByText(/no WhatsApp number for Tom/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^I sent it/ })).toBeInTheDocument();
  });
});
