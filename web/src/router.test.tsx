import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { createAppRouter } from "@/router";

function renderAt(path: string) {
  const router = createAppRouter(createMemoryHistory({ initialEntries: [path] }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the app", () => {
  it("shows the wordmark and the API's readiness at /", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(Response.json({ database: "ok", worker: "ok" }))),
    );
    renderAt("/");
    expect(await screen.findByText("jess")).toBeInTheDocument();
    expect(await screen.findByText("Ready.")).toBeInTheDocument();
  });

  it("shows the not-found screen at an unknown address", async () => {
    renderAt("/no/such/page");
    expect(await screen.findByRole("heading", { name: "Nothing here" })).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/");
  });
});
