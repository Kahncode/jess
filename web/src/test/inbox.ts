// The Inbox's tests' cards, one of each template, and their helpers.

import { onlineManager } from "@tanstack/react-query";
import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

import { updatingEnded } from "@/lib/updating";
import { card } from "@/test/fake-jess";
import { fakeEventSource } from "@/test/fakes";

export const DENTIST = card("dentist", {
  template: "choose",
  title: "Which time for the dentist?",
  line: "Thursday needs **no travel**.",
  options: [
    { key: "thu", label: "Thursday", suggested: true },
    { key: "tue", label: "Tuesday", suggested: false },
  ],
});
export const LISBON = card("lisbon", {
  template: "confirm",
  title: "Which time zone in Lisbon?",
  line: null,
  yes_label: "Plan in Lisbon time",
  no_label: "Keep home time",
});
export const RENT = card("rent", {
  template: "fill_in",
  title: "How much is the new rent?",
  line: null,
  field: { label: "Rent", kind: "number", unit: "EUR" },
});
export const QUOTE = card("quote", {
  template: "approve",
  title: "Send this email",
  facts: [{ label: "To", value: "marta@contoso.example" }],
  warning: null,
  yes_label: "Send it",
  no_label: "Don't send",
});

/** Each test: Thursday 17/12/26 at noon, and the live stream faked; then everything set back. */
export function inboxTests() {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T12:00:00Z") });
    fakeEventSource();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    onlineManager.setOnline(true);
    updatingEnded();
  });
}

export const press = (key: string) => {
  fireEvent.keyDown(document.body, {
    key,
    code: /^\d$/.test(key) ? `Digit${key}` : `Key${key.toUpperCase()}`,
  });
};
export const tap = (name: RegExp | string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};
/** The keys on the open card's answers: "Talk about it", under it, has its own. */
export const keysShown = () =>
  [...document.querySelectorAll(".inbox-scroll kbd")]
    .filter((kbd) => !kbd.closest("button")?.textContent.startsWith("Talk about it"))
    .map((kbd) => kbd.textContent);
export const fillRent = () => {
  fireEvent.change(screen.getByRole("textbox", { name: "Rent (EUR)" }), {
    target: { value: "1200" },
  });
};
export const saved = (label: string) => screen.findByText(`Saved here: ${label}. Not sent yet.`);
export const FAILURE = card(
  "failure",
  {
    template: "choose",
    title: "The invoice check failed twice.",
    line: "I'll try again at 14:00.",
    options: [
      { key: "try_now", label: "Try it now", suggested: false },
      { key: "stop", label: "Stop reminding me", suggested: false },
    ],
  },
  {
    kind: "runs.failed",
    beside: {
      kind: "failure",
      since: "2026-12-17T09:00:00Z",
      tries: 2,
      last_at: "2026-12-17T10:05:00Z",
      next_at: "2026-12-17T14:00:00Z",
      last_worked_at: null,
      work: 'invoice-check.py exited with 1\nmail folder "Invoices" not found',
    },
  },
);
