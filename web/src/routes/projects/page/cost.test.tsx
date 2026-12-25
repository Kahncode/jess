import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
import { fakeModels, modelAnswers } from "@/test/fake-models";
import { FakeItems, item } from "@/test/items";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The page open: its costs are read after it. */
async function show(address: string) {
  const models = fakeModels();
  const items = new FakeItems([
    item("p1", { title: "Workshop", preset: "project" }),
    item("t1", { title: "Find examples", parent_id: "p1" }),
  ]);
  const cost = { this_month: 0.09, total: 1.4 };
  serve(
    items.routes({
      ...modelAnswers(models),
      "GET /api/costs/items/*": () => Response.json(cost),
    }),
  );
  renderAt(address);
  await screen.findByRole("button", { name: "More" });
  return models;
}

const section = () => screen.findByRole("region", { name: "Model and search costs" });

it("shows what a task cost, with no limit to set", async () => {
  await show("/projects/t1");
  const costs = await section();
  expect(costs).toHaveTextContent("So far$1.40");
  expect(within(costs).queryByRole("textbox")).toBeNull();
});

it("sets a project's own limit beside what it cost this month", async () => {
  const models = await show("/projects/p1");
  const costs = await section();
  expect(costs).toHaveTextContent("This month$0.09");
  const most = await within(costs).findByLabelText("Most a month for Workshop, in dollars");
  fireEvent.change(most, { target: { value: "5" } });
  fireEvent.blur(most);
  await waitFor(() => {
    expect(models.writes).toEqual([
      ["PUT /api/costs/limits", { target: { project_id: "p1" }, amount: 5 }],
    ]);
  });
});
