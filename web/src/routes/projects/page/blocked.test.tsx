// What blocks an item, on its page: adding and removing with the keyboard, a loop named, and the way to the others.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function open(links: FakeItems["links"] = []) {
  const fake = new FakeItems([
    item("invite", { title: "Send the invitations" }),
    item("venue", { title: "Book the venue" }),
    item("guests", { title: "Agree the guest list", status: "done" }),
    item("menus", { title: "Print the menus" }),
  ]);
  fake.links = links;
  serve(fake.routes());
  renderAt("/projects/invite");
  return fake;
}

const part = async () => within(await screen.findByRole("region", { name: "Blocked by" }));

it("adds the first blocker from the More menu with the keyboard, and Undo takes it back", async () => {
  const fake = open();
  fireEvent.click(await screen.findByRole("button", { name: "More" }));
  expect(screen.queryByRole("region", { name: "Blocked by" })).toBeNull();
  fireEvent.click(screen.getByRole("menuitem", { name: "Blocked by" }));
  const blocked = await part();
  const field = blocked.getByRole("textbox", { name: "Add what has to come first" });
  await waitFor(() => {
    expect(field).toHaveFocus();
  });
  fireEvent.change(field, { target: { value: "venue" } });
  await blocked.findByRole("button", { name: "Add Book the venue" });
  fireEvent.keyDown(field, { key: "Enter" });

  await blocked.findByRole("button", { name: "Remove Book the venue from blocked by" });
  expect(fake.sent[0]?.body).toEqual({
    kind: "blocks",
    from_item_id: "venue",
    to_item_id: "invite",
  });
  fireEvent.click(await screen.findByRole("button", { name: /^Undo/ }));
  await screen.findByText("Undone");
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["change_sets", "item_links"] });
  });
  await blocked.findByText("Nothing.");
});

it("says what it still waits for, leads there, and removes one", async () => {
  const fake = open([
    { id: "l1", from: "venue", to: "invite" },
    { id: "l2", from: "guests", to: "invite" },
    { id: "l3", from: "invite", to: "menus" },
  ]);
  const blocked = await part();
  // The one that is done no longer blocks
  expect(blocked.getByText("Not planned before the one still open below.")).toBeInTheDocument();
  const holds = within(blocked.getByRole("group", { name: "It blocks" }));
  expect(holds.getByRole("link", { name: "Print the menus" })).toHaveAttribute(
    "href",
    "/projects/menus",
  );

  fireEvent.click(blocked.getByRole("button", { name: "Edit what blocks it" }));
  fireEvent.click(blocked.getByRole("button", { name: "Remove Print the menus from blocks" }));
  await waitFor(() => {
    expect(blocked.queryByRole("link", { name: "Print the menus" })).toBeNull();
  });
  expect(fake.sent).toEqual([{ method: "DELETE", path: "/api/links/l3", body: undefined }]);
});

it("names what a loop goes through", async () => {
  const fake = open([{ id: "l1", from: "invite", to: "menus" }]);
  fake.loop = ["venue", "menus", "guests", "invite"];
  fake.inNext = "menus";
  const blocked = await part();
  fireEvent.click(blocked.getByRole("button", { name: "Edit what blocks it" }));
  const field = blocked.getByRole("textbox", { name: "Add what has to come first" });
  fireEvent.change(field, { target: { value: "venue" } });
  fireEvent.click(await blocked.findByRole("button", { name: "Add Book the venue" }));
  expect(await blocked.findByRole("alert")).toHaveTextContent(
    `"Book the venue" already waits for "Print the menus", which is in "Agree the guest list", which waits for this one. They can't wait for each other.`,
  );
});
