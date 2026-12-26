import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, held, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** The page of a task, whose split ends so once the test releases it. */
async function split(ended: { said: string; change_set_id: string | null }) {
  const { until, release } = held();
  const undone = vi.fn();
  const fake = new FakeItems([item("t1", { title: "Move house" })]);
  serve(
    fake.routes({
      "POST /api/items/t1/split": () => Response.json({ run_id: "r1" }),
      "GET /api/items/t1/split/r1": async () => {
        await until;
        if (ended.change_set_id) fake.make({ title: "Book the van", parent_id: "t1" });
        return Response.json({ done: true, ...ended });
      },
      "POST /api/activity/c1/undo": (url) => {
        undone(url.pathname);
        return Response.json({ change_set_id: "u", summary: "Undone", value: null });
      },
    }),
  );
  renderAt("/projects/t1");
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Split it into steps" }));
  expect(await screen.findByText("Splitting it…")).toBeInTheDocument();
  release();
  return undone;
}

it("splits a task, showing its steps and how many, with Undo", async () => {
  const undone = await split({ said: "Added 8 tasks", change_set_id: "c1" });

  expect(await screen.findByText("Added 8 tasks")).toBeInTheDocument();
  expect((await screen.findAllByText("Book the van")).length).toBeGreaterThan(0);
  expect(screen.queryByText("Splitting it…")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /Undo/ }));
  await waitFor(() => {
    expect(undone).toHaveBeenCalledWith("/api/activity/c1/undo");
  });
});

it("says why when it wasn't split", async () => {
  await split({ said: "It is one piece of work", change_set_id: null });

  expect(await screen.findByRole("alert")).toHaveTextContent("It is one piece of work");
  expect(screen.queryByRole("button", { name: /Undo/ })).toBeNull();
});
