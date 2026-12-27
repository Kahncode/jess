// An email whose every word tries to run something, and a message Jess wrote, as the mail cards get them.

import { expect } from "vitest";

export const EVIL = '<img src="https://track.example/p.png" onerror="alert(1)">';
export const RUNS = "[Click](javascript:alert(1)) <script>alert(2)</script>";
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
export const READ = { "GET /api/mail/emails/e1": () => Response.json(EMAIL) };

export const message = (text: string) => ({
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

/** Nothing of an email became an element of the page: no picture, no script, no link that runs. */
export function expectOnlyText() {
  expect(document.querySelector("img[src^='http'], script[src], [onerror]")).toBeNull();
  for (const link of document.querySelectorAll("a[href]"))
    expect(link.getAttribute("href")).toMatch(/^(\/|https:)/);
}
