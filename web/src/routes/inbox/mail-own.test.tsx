// What you send yourself (daily-1-mail.js): a draft that is in Gmail, and a message for WhatsApp.

import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { inboxTests, tap } from "@/test/inbox";
import { EVIL, expectOnlyText, message, READ } from "@/test/mail";

inboxTests();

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
