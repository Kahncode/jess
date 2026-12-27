import { fireEvent, screen, within, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeSettings, label, space } from "@/test/fake-settings";

beforeEach(() => {
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function lineOf(name: string) {
  const line = (await screen.findByText(name)).closest<HTMLElement>(".line");
  if (!line) throw new Error(`No line for ${name}`);
  return within(line);
}

it("moves everything out of a space it removes, in one write that can be undone", async () => {
  const jess = fakeSettings({ spaces: [space("w", "Work", 23), space("p", "Personal")] });
  renderAt("/settings/spaces");

  fireEvent.click((await lineOf("Work")).getByRole("button", { name: "Remove" }));
  const card = screen.getByRole("region", { name: "Move what is in Work first" });
  expect(card).toHaveTextContent("Work holds 23 tasks.");
  fireEvent.click(within(card).getByRole("button", { name: "Move it all to Personal" }));

  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();
  expect(jess.writes).toEqual([["DELETE /api/spaces/w?move_to=p", undefined]]);
});

it("keeps the only space left, with no Remove", async () => {
  fakeSettings({ spaces: [space("w", "Work", 3)] });
  renderAt("/settings/spaces");

  const work = await lineOf("Work");
  expect(work.getByText("Your only space, so it stays")).toBeInTheDocument();
  expect(work.queryByRole("button", { name: "Remove" })).toBeNull();
});

it("offers to merge a label renamed to the name of another", async () => {
  const jess = fakeSettings({
    spaces: [space("w", "Work")],
    labels: [label("h", "Health", 3), label("f", "Fitness", 2)],
  });
  renderAt("/settings/spaces");

  fireEvent.click(await screen.findByRole("button", { name: "Rename Fitness" }));
  fireEvent.change(screen.getByRole("textbox", { name: "New name for Fitness" }), {
    target: { value: "health" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  const card = await screen.findByRole("region", { name: "Merge Fitness into Health?" });
  fireEvent.click(within(card).getByRole("button", { name: "Merge them" }));

  await waitFor(() => {
    expect(jess.writes).toEqual([["POST /api/labels/f/merge", { into_label_id: "h" }]]);
  });
});
