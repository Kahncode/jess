import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { useNow } from "@/shell/now";

afterEach(() => {
  vi.useRealTimers();
});

it("moves on as each minute begins, so a day ends at midnight and not up to a minute later", () => {
  vi.useFakeTimers({ now: new Date("2026-12-17T23:58:30Z") });
  const { result } = renderHook(useNow);
  const minutes: string[] = [];
  for (const wait of [30_000, 60_000]) {
    act(() => {
      vi.advanceTimersByTime(wait);
    });
    minutes.push(result.current.toISOString());
  }
  expect(minutes).toEqual(["2026-12-17T23:59:00.000Z", "2026-12-18T00:00:00.000Z"]);
});
