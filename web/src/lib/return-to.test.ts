import { describe, expect, it } from "vitest";

import { returnTo } from "@/lib/return-to";

describe("after signing in", () => {
  it.each([
    ["/", "/"],
    ["/inbox?item=4#note", "/inbox?item=4#note"],
    [undefined, "/"],
    ["", "/"],
    ["inbox", "/"],
    ["//elsewhere.example/page", "/"],
    ["/\\elsewhere.example", "/"],
    ["/\t/elsewhere.example", "/"],
    ["https://elsewhere.example/", "/"],
    ["javascript:alert(1)", "/"],
    ["/sign-in?next=/inbox", "/"],
  ])("goes from %j to %j: never another site", (next, expected) => {
    expect(returnTo(next)).toBe(expected);
  });
});
