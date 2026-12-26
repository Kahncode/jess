// A page's text: what is edited is never its header, and what is read hides nothing but the lists shown beside it.

import { expect, it } from "vitest";

import { readable, splitDay, splitHeader, withHeader } from "./text";

it.each([
  ["no header", "Words\n---\nMore", "Words\n---\nMore"],
  ["a header", "---\ntype: note\n---\nWords", "Words"],
  ["a header never closed", "---\ntype: note\nWords", "---\ntype: note\nWords"],
  ["Windows line breaks", "---\r\ntype: note\r\n---\r\nOne\r\nTwo", "One\r\nTwo"],
])("gives the file back as it was after an edit: %s", (_, file, body) => {
  expect(splitHeader(file).body).toBe(body);
  expect(withHeader(file, body.replace(/\r\n/g, "\n"))).toBe(file);
});

it.each([
  [
    "the lists shown apart",
    "Intro\n\n## Facts\n- One\n  more of it\n\n## Links\n- [[Marta]]",
    "Intro",
  ],
  ["words under a list's heading", "## Facts\nNot a fact\n- One", "Not a fact"],
  ["a link said with words", "## Links\n- [[Marta]] pays", "- [[Marta]] pays"],
  ["a section after them", "## Facts\n- One\n\n## Prices\n- 3,000", "## Prices\n- 3,000"],
  [
    "code that looks like a list of facts",
    "```\n## Facts\n- One\n```",
    "```\n## Facts\n- One\n```",
  ],
])("reads %s", (_, text, read) => {
  expect(readable(text)).toBe(read);
});

it.each([
  ["First quote sent, 2026-10-20", "First quote sent", "2026-10-20"],
  ["Quote, second version, 2026-11-06", "Quote, second version", "2026-11-06"],
  ["First quote sent", "First quote sent", null],
  ["Moved on 2026-10-20, to Lyon", "Moved on 2026-10-20, to Lyon", null],
  ["Sent, 2026-02-31", "Sent, 2026-02-31", null],
  ["Sent, 2026-13-45", "Sent, 2026-13-45", null],
])("takes the day an entry of the history ends with: %s", (entry, said, on) => {
  expect(splitDay(entry)).toEqual({ said, on });
});
