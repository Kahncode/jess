import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { connectLive, liveQuery } from "@/shell/live";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

let client: QueryClient;

beforeEach(async () => {
  fakeEventSource();
  client = new QueryClient();
  for (const table of ["spaces", "items"])
    await client.query(
      liveQuery({ queryKey: [table], queryFn: () => Promise.resolve(0), tables: [table] }),
    );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const stale = () =>
  client
    .getQueryCache()
    .getAll()
    .filter((query) => query.state.isInvalidated)
    .map((query) => query.queryKey[0]);

it("refetches the queries that read a table a change wrote", () => {
  connectLive(client, { onRefused: vi.fn() });
  FakeEventSource.latest().emit("changed", { tables: ["change_sets", "spaces"] });
  expect(stale()).toEqual(["spaces"]);
});

it("refetches what was read before the stream opened, which tells only what comes after", () => {
  client.setQueryData(["session"], true);
  connectLive(client, { onRefused: vi.fn() });
  FakeEventSource.latest().emit("ready");
  expect(stale()).toEqual(["spaces", "items"]);
});

it("refetches everything after a gap the server can't replay", () => {
  connectLive(client, { onRefused: vi.fn() });
  FakeEventSource.latest().emit("reset");
  expect(stale()).toEqual(["spaces", "items"]);
});

it("checks the session when the stream is refused, then opens a new one and refetches everything", () => {
  vi.useFakeTimers();
  const onRefused = vi.fn();
  connectLive(client, { onRefused });

  FakeEventSource.latest().refuse();
  expect(onRefused).toHaveBeenCalledOnce();
  vi.runOnlyPendingTimers();
  expect(FakeEventSource.opened).toHaveLength(2);
  FakeEventSource.latest().emit("ready");

  expect(stale()).toEqual(["spaces", "items"]);
});
