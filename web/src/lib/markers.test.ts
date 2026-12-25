import { describe, expect, it, vi } from "vitest";

import { Formatter } from "@/lib/format";
import { written } from "@/lib/markers";

describe("markers in what Jess wrote", () => {
  it.each([
    ["Due {{date:2026-12-22}}.", "Due Tue 22/12."],
    ["At {{time:2026-12-22T16:30}}", "At Tue 22/12 16:30"],
    ["It costs {{amount:11.40 EUR}}", "It costs €11.40"],
    ["Odd {{date:soon}} stays", "Odd {{date:soon}} stays"],
    ["Still coming {{date:2026-1", "Still coming "],
    ["Still coming {{date:2026-12-22}", "Still coming "],
  ])("%s", (text, expected) => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 14, 12) });
    expect(written(new Formatter("en-GB"), text)).toBe(expected);
    vi.useRealTimers();
  });
});
