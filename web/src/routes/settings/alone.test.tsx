import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeSettings, space } from "@/test/fake-settings";
import { fakeEventSource, FakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const levels = (name: string) => within(screen.getByRole("group", { name }));

it("takes a permission back, and allows another in the space chosen up to its limit", async () => {
  const rule = { id: "r1", space_id: "w", recipient: null, level: "tell" } as const;
  const writes: unknown[] = [];
  let rules: Schemas["TrustRuleView"][] = [rule];
  const written = (value: unknown) =>
    Response.json({ change_set_id: "c1", summary: "Changed it", value });
  fakeSettings({ spaces: [space("w", "Work"), space("p", "Personal")] }, undefined, {
    "GET /api/trust": () =>
      Response.json([
        {
          connection: "jess",
          name: "Your plan and tasks",
          actions: [
            {
              action: "add.photo.task",
              does: "add photo tasks",
              ceiling: "silent",
              space_id: null,
              rules,
            },
            {
              action: "delete.old",
              does: "delete old ones",
              ceiling: "tell",
              space_id: null,
              rules: [],
            },
          ],
        },
      ] satisfies Schemas["ConnectionActions"][]),
    "DELETE /api/trust/rules/*": (url) => {
      writes.push(url.pathname);
      rules = [];
      return written(null);
    },
    "PUT /api/trust/rules": (_, { body }) => {
      writes.push(body);
      return written(rule);
    },
  });
  renderAt("/settings/what-i-can-do-alone");
  await screen.findByText("I do these without asking");
  expect(screen.getByRole("button", { name: /^Your plan and tasks/ })).toHaveTextContent(
    "1 of 2 without asking",
  );

  fireEvent.click(levels("Add photo tasks, Work").getByRole("button", { name: "Ask me" }));
  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();
  FakeEventSource.latest().emit("changed", { tables: ["trust_rules"] });
  expect(await screen.findByText("Nothing here happens without your yes.")).toBeInTheDocument();

  fireEvent.click(levels("Space").getByRole("button", { name: "Personal" }));
  const deleting = levels("Delete old ones, Personal");
  expect(deleting.getByRole("button", { name: "Just do it" })).toBeDisabled();
  fireEvent.click(deleting.getByRole("button", { name: "Tell me after" }));

  await waitFor(() => {
    expect(writes).toEqual([
      "/api/trust/rules/r1",
      { connection: "jess", action: "delete.old", space_id: "p", level: "tell" },
    ]);
  });
});

it("opens on the rule asked for, finds actions, and loosens, tightens or removes a rule for one person", async () => {
  const forEva = {
    id: "r2",
    space_id: "w",
    recipient: "eva@contoso.example",
    level: "tell",
  } as const;
  const move = {
    action: "move",
    does: "move events with guests",
    ceiling: "silent",
    space_id: null,
    rules: [forEva],
  } as const;
  const writes: unknown[] = [];
  let rules: Schemas["TrustRuleView"][] = [forEva];
  const written = (value: unknown) => Response.json({ change_set_id: "c1", summary: "OK", value });
  fakeSettings({ spaces: [space("w", "Work")] }, undefined, {
    "GET /api/trust": () =>
      Response.json([
        { connection: "jess", name: "Jess", actions: [{ ...move, action: "own", rules: [] }] },
        {
          connection: "g",
          name: "Google, work account",
          actions: [
            { ...move, rules },
            { action: "delete", does: "delete events", ceiling: "ask", space_id: null, rules: [] },
          ],
        },
      ] satisfies Schemas["ConnectionActions"][]),
    "DELETE /api/trust/rules/*": (url) => {
      writes.push(url.pathname);
      rules = [];
      return written(null);
    },
    "PUT /api/trust/rules": (_, { body }) => {
      writes.push((body as { level: string }).level);
      return written(forEva);
    },
  });
  renderAt("/settings/what-i-can-do-alone?open=r2");
  await screen.findByRole("heading", { name: "Google, work account" });
  const name = "Move events with guests, Work, only for eva@contoso.example";
  expect(levels(name).getByRole("button", { name: "Tell me after" })).toHaveFocus();
  // For everyone else it still asks
  expect(levels("Move events with guests, Work")).toBeDefined();
  // What always asks can't be loosened
  for (const level of ["Tell me after", "Just do it"])
    expect(levels("Delete events, Work").getByRole("button", { name: level })).toBeDisabled();

  const find = screen.getByRole("searchbox", { name: "Find an action" });
  fireEvent.change(find, { target: { value: "EVA@" } });
  expect(screen.queryByRole("group", { name: "Delete events, Work" })).toBeNull();
  const wrote = (all: unknown[]) =>
    waitFor(() => {
      expect(writes).toEqual(all);
    });
  fireEvent.click(levels(name).getByRole("button", { name: "Just do it" }));
  await wrote(["silent"]);
  fireEvent.click(levels(name).getByRole("button", { name: "Ask me" }));
  await wrote(["silent", "ask"]);
  fireEvent.click(screen.getByRole("button", { name: `Remove: ${name}` }));
  await wrote(["silent", "ask", "/api/trust/rules/r2"]);
  // The rule gone, its connection stays open, on a phone too
  fireEvent.change(find, { target: { value: "" } });
  FakeEventSource.latest().emit("changed", { tables: ["trust_rules"] });
  await waitFor(() => {
    expect(screen.queryByRole("group", { name })).toBeNull();
  });
  const heading = screen.getByRole("heading", { name: "Google, work account" });
  expect(heading.closest(".panes")).toHaveAttribute("data-open", "entry");
  fireEvent.change(find, { target: { value: "sell" } });
  expect(screen.getByText("Nothing matches.")).toBeInTheDocument();
});

it("lists the work it takes apart, each kind in its space, told at least, and takes one back", async () => {
  const rule = { id: "r1", space_id: "p", recipient: null, level: "tell" } as const;
  const kind = { ceiling: "silent", space_id: "p" } as const;
  const taken: string[] = [];
  fakeSettings({ spaces: [space("w", "Work"), space("p", "Personal")] }, undefined, {
    "GET /api/trust": () =>
      Response.json([
        {
          connection: "jess",
          name: "Jess",
          actions: [
            { ...kind, action: "own", does: "move tasks", space_id: null, rules: [] },
            { ...kind, action: "work.a", does: "compare offers", rules: [rule] },
            { ...kind, action: "work.b", does: "prepare bills", rules: [] },
          ],
        },
      ] satisfies Schemas["ConnectionActions"][]),
    "DELETE /api/trust/rules/*": (url) => {
      taken.push(url.pathname);
      return Response.json({ change_set_id: "c1", summary: "OK", value: null });
    },
  });
  renderAt("/settings/what-i-can-do-alone?open=work");
  await screen.findByRole("heading", { name: "Work I take" });
  expect(screen.getByRole("button", { name: /^Work I take/ })).toHaveTextContent("1 of 2");
  expect(screen.queryByRole("group", { name: "Move tasks, Work" })).toBeNull();

  const names = (group: string) =>
    levels(group)
      .getAllByRole("button")
      .map((button) => button.textContent);
  expect(names("Prepare bills, Personal")).toEqual(["Ask me", "Tell me after"]);
  fireEvent.click(levels("Compare offers, Personal").getByRole("button", { name: "Ask me" }));
  await waitFor(() => {
    expect(taken).toEqual(["/api/trust/rules/r1"]);
  });
});
