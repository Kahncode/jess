import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { api } from "@/api/client";
import { DEFAULT_KEYS } from "@/shell/keys";
import { ShortcutProvider } from "@/shell/shortcuts";
import { UndoProvider } from "@/shell/undo";
import { useWrite } from "@/shell/undo-context";
import { serve } from "@/test/fakes";

afterEach(() => {
  vi.unstubAllGlobals();
});

function AddSpace() {
  const write = useWrite();
  const add = () =>
    void write((init) => api.POST("/api/spaces", { body: { name: "Work" }, ...init }));
  return (
    <button type="button" onClick={add}>
      Add
    </button>
  );
}

function renderLine() {
  const fetch = serve({
    "POST /api/spaces": () =>
      Response.json({ change_set_id: "c1", summary: 'Added the space "Work"', value: {} }),
    "POST /api/activity/c1/undo": () =>
      Response.json({ change_set_id: "c2", summary: 'Undid: Added the space "Work"', value: null }),
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ShortcutProvider keys={DEFAULT_KEYS}>
        <UndoProvider>
          <AddSpace />
        </UndoProvider>
      </ShortcutProvider>
    </QueryClientProvider>,
  );
  return fetch;
}

it.each([
  ["its button", () => fireEvent.click(screen.getByRole("button", { name: "Undo" }))],
  ["its key", () => fireEvent.keyDown(document.body, { key: "z", code: "KeyZ" })],
])("undoes the last action from the line, with %s", async (_, undo) => {
  const fetch = renderLine();
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(await screen.findByRole("status")).toHaveTextContent('Added the space "Work"');

  undo();

  expect(await screen.findByText('Undid: Added the space "Work"')).toBeInTheDocument();
  // Nothing left to undo: an undo isn't undone from the line
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  const urls = fetch.mock.calls.map(([request]) => new URL((request as Request).url).pathname);
  expect(urls).toEqual(["/api/spaces", "/api/activity/c1/undo"]);
});
