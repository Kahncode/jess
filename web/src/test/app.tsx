// Rendering the whole app at an address, as main.tsx does, for tests of screens through the router.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { cleanup, render, screen } from "@testing-library/react";
import { beforeAll, vi } from "vitest";

import { createAppRouter } from "@/router";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

export function renderAt(path: string) {
  // One client, as main.tsx has: the router's session check reads what signing in wrote
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createAppRouter(queryClient, createMemoryHistory({ initialEntries: [path] }));
  const view = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, queryClient, ...view };
}

// The first render in a file runs React, jsdom and the by-role queries for the first time, which takes several times as
// long as the next one. An item's page, which uses most of them, is rendered once before the file's tests, so that no
// test's `findBy…` waits for it. Importing this module registers it: a file that never renders the app doesn't pay.
beforeAll(async () => {
  fakeEventSource();
  serve(
    new FakeItems([item("p1", { preset: "project" }), item("t1", { parent_id: "p1" })]).routes({}),
  );
  const { queryClient } = renderAt("/projects/t1");
  // Not a test's wait: this is the slow render itself, so only the hook's own limit (10 s) should stop it
  await screen.findByRole("region", { name: "Facts" }, { timeout: 9_000 });
  cleanup();
  queryClient.clear();
  vi.unstubAllGlobals();
});
