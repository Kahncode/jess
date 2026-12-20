import { afterEach, expect, it, vi } from "vitest";

import { CSRF_HEADER, IDEMPOTENCY_HEADER, RETRY_DELAYS_MS, write } from "@/lib/api";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("sends a write again with the same key while the network fails", async () => {
  vi.useFakeTimers();
  const fetch = vi
    .fn<(path: string, init: RequestInit) => Promise<Response>>()
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce(Response.json({ change_set_id: null }));
  vi.stubGlobal("fetch", fetch);

  const answer = write("/api/spaces", { name: "Work" });
  await vi.advanceTimersByTimeAsync(RETRY_DELAYS_MS[0] ?? 0);

  expect((await answer).ok).toBe(true);
  const sent = fetch.mock.calls.map(([, init]) => new Headers(init.headers));
  expect(sent.map((headers) => headers.get(CSRF_HEADER))).toEqual(["1", "1"]);
  expect(new Set(sent.map((headers) => headers.get(IDEMPOTENCY_HEADER))).size).toBe(1);
});
