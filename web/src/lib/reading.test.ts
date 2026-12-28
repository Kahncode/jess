import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { pauseReading, read, resumeReading, stopReading, useReading } from "@/lib/reading";
import { FakeAudioContext, fakeSound, sound } from "@/test/fake-sound";

const asked: { text: string; signal: AbortSignal }[] = [];
let answer: () => Response | Promise<Response>;

beforeEach(() => {
  asked.length = 0;
  answer = () => sound(20);
  fakeSound();
  vi.stubGlobal("fetch", (_: string, init: RequestInit) => {
    const { text } = JSON.parse(init.body as string) as { text: string };
    if (init.signal) asked.push({ text, signal: init.signal });
    return Promise.resolve(answer());
  });
});

afterEach(() => {
  act(stopReading);
  vi.unstubAllGlobals();
});

const texts = () => asked.map(({ text }) => text);
const pass = (seconds: number) =>
  act(async () => {
    FakeAudioContext.latest().pass(seconds);
    await Promise.resolve();
  });
/** Everything asked for so far is there to be heard. */
const came = (seconds: number) =>
  waitFor(() => {
    expect(FakeAudioContext.latest().pieces.at(-1)?.end).toBeCloseTo(seconds, 0);
  });

function start(id = "a", parts = ["One.", "Two.", "Three."]) {
  act(() => {
    read(id, parts);
  });
}

it("plays several minutes with no gap, asking for each part once little is left to hear", async () => {
  const { result } = renderHook(useReading);
  start("a", ["1", "2", "3", "4", "5", "6", "7", "8", "9"]);
  expect(result.current?.state).toBe("starting");
  await came(20);
  expect(result.current?.state).toBe("playing");
  await pass(5);
  expect(texts()).toEqual(["1"]);
  for (let part = 2; part <= 9; part++) {
    await pass(part === 2 ? 6 : 20);
    await came(part * 20);
    expect(texts()).toHaveLength(part);
  }
  const { pieces } = FakeAudioContext.latest();
  expect(pieces.every(({ start: at }, i) => i === 0 || at === pieces[i - 1]?.end)).toBe(true);
  await pass(30);
  await waitFor(() => {
    expect(result.current).toBeNull();
  });
  expect(FakeAudioContext.latest().state).toBe("closed");
});

it("stops the first when a second is played, and its call with it", async () => {
  const { result } = renderHook(useReading);
  answer = () => new Promise<Response>(() => undefined);
  start("a");
  await waitFor(() => {
    expect(asked).toHaveLength(1);
  });
  start("b");
  await waitFor(() => {
    expect(asked).toHaveLength(2);
  });
  expect(asked[0]?.signal.aborted).toBe(true);
  expect(asked[1]?.signal.aborted).toBe(false);
  expect(FakeAudioContext.made.map(({ state }) => state)).toEqual(["closed", "running"]);
  expect(result.current?.id).toBe("b");
  act(stopReading);
  expect(asked[1]?.signal.aborted).toBe(true);
  expect(result.current).toBeNull();
  await Promise.resolve();
  expect(texts()).toEqual(["One.", "One."]);
});

it("asks for nothing while paused, by you or by a call", async () => {
  const { result } = renderHook(useReading);
  start();
  await came(20);
  act(() => {
    pauseReading();
  });
  expect(result.current?.state).toBe("paused");
  await pass(15);
  expect(texts()).toEqual(["One."]);
  act(() => {
    resumeReading();
  });
  expect(result.current?.state).toBe("playing");
  await act(() => FakeAudioContext.latest().suspend());
  expect(result.current?.state).toBe("paused");
});

it("says why it can't go on, once what came was heard", async () => {
  const { result } = renderHook(useReading);
  start();
  await came(20);
  answer = () => Response.json({ error: "over_limit" }, { status: 409 });
  await pass(12);
  expect(result.current?.state).toBe("playing");
  await pass(10);
  await waitFor(() => {
    expect(result.current).toEqual({ id: "a", state: "failed", code: "over_limit" });
  });
});
