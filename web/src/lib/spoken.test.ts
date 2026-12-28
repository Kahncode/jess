import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Formatter } from "@/lib/format";
import { inParts, PART_CHARACTERS, spokenWords } from "@/lib/spoken";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 14, 12) });
});

afterEach(() => {
  vi.useRealTimers();
});

it.each([
  ["## Your *week*\n\n- **Monday**: call `Tom`\n1. Rest!", "Your week. Monday: call Tom. Rest!"],
  ["See [the quote](https://example.com/a_(b)) at https://example.com/x?y=1.", "See the quote at."],
  ["Look: [https://example.com](https://example.com) (www.example.com)", "Look:"],
  [
    "Due {{date:2026-12-22}}, 2027-01-14 at worst",
    "Due Tuesday 22 December, 14 January 2027 at worst.",
  ],
  [
    "At {{time:2026-12-15T09:30}} it costs {{amount:11.40 EUR}}",
    "At Tomorrow, 09:30 it costs €11.40.",
  ],
  ["| Who | When |\n| --- | --- |\n| Tom | noon |\n---\n```\nx\n```", "Who, When. Tom, noon. x."],
  ["Done 🎉", "Done."],
  ["🎉\n\nhttps://example.com", ""],
])("says %j", (text, words) => {
  expect(spokenWords(new Formatter("en-GB"), text)).toBe(words);
});

it("cuts a long text between sentences, loses no word, and begins with a short part", () => {
  const sentence = "It costs 11.40 for each of the three of you, and lunch is at noon.";
  const endless = `${"word ".repeat(150)}end.`;
  const words = [...Array<string>(20).fill(sentence), endless, "Bye."].join(" ");
  const parts = inParts(words);
  expect(parts.join(" ")).toBe(words);
  expect(Math.max(...parts.map((part) => part.length))).toBeLessThanOrEqual(PART_CHARACTERS);
  expect(parts[0]).toBe(sentence);
  expect(parts[1]?.endsWith("noon.")).toBe(true);
  expect(inParts("漢".repeat(PART_CHARACTERS + 1))).toHaveLength(2);
});
