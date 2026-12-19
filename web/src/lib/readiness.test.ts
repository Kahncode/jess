import { afterEach, describe, expect, it, vi } from "vitest";

import { describeReadiness, fetchReadiness, type Readiness } from "@/lib/readiness";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("describeReadiness", () => {
  it.each<[Readiness | null | undefined, string]>([
    [undefined, "checking"],
    [null, "not-ready"],
    [{ database: "unavailable", worker: "unknown" }, "not-ready"],
    [{ database: "ok", worker: "stale" }, "not-ready"],
    [{ database: "ok", worker: "ok" }, "ready"],
  ])("%j is %s, in words", (readiness, status) => {
    const described = describeReadiness(readiness);
    expect(described.status).toBe(status);
    expect(described.words).not.toBe("");
  });

  it("names what is wrong", () => {
    expect(describeReadiness({ database: "unavailable", worker: "unknown" }).words).toMatch(
      /database/,
    );
    expect(describeReadiness({ database: "ok", worker: "stale" }).words).toMatch(/worker/);
  });
});

describe("fetchReadiness", () => {
  it("reads the body of a 503", async () => {
    const body = { database: "ok", worker: "stale", seconds_since_worker_tick: 90 };
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json(body, { status: 503 }))),
    );
    expect(await fetchReadiness()).toEqual({ database: "ok", worker: "stale" });
  });

  it.each([
    ["a page that isn't the API's", () => Promise.resolve(new Response("<html>", { status: 502 }))],
    ["a network error", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("is null for %s", async (_what, answer) => {
    vi.stubGlobal("fetch", vi.fn(answer));
    expect(await fetchReadiness()).toBeNull();
  });
});
