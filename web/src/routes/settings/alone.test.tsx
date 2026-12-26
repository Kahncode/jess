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
            { action: "add.photo.task", does: "add photo tasks", ceiling: "silent", rules },
            { action: "delete.old", does: "delete old ones", ceiling: "tell", rules: [] },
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
