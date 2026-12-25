import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeSettings } from "@/test/fake-settings";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** A Jess holding a soul file of at most 20 characters. */
function show(body = "Be dry.") {
  const soul = { body, revision_id: "r1", cap: 20 };
  const saved: unknown[] = [];
  fakeSettings({}, undefined, {
    "GET /api/agreement/soul": () => Response.json(soul),
    "PUT /api/agreement/soul": (_, sent) => {
      const save = sent.body as { body: string; base_revision_id: string | null };
      saved.push(save);
      if (save.base_revision_id !== soul.revision_id)
        return Response.json(
          { error: "body_changed", yours: save.body, current: { ...soul } },
          { status: 409 },
        );
      Object.assign(soul, { body: save.body, revision_id: `r${String(saved.length + 1)}` });
      return Response.json({ change_set_id: "c1", summary: "Changed it", value: soul });
    },
  });
  renderAt("/settings/how-to-work-with-me");
  return { soul, saved };
}

const field = () => screen.findByRole("textbox", { name: "Voice and character" });

it("says how full it is, and saves nothing over the most it holds", async () => {
  const { saved } = show();
  const text = await field();
  expect(screen.getByRole("meter")).toHaveAttribute("aria-valuetext", "35% full");

  // Each is one character, as Jess counts them
  fireEvent.change(text, { target: { value: "🙂".repeat(20) } });
  expect(screen.getByRole("meter")).toHaveAttribute("aria-valuetext", "100% full");
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  fireEvent.change(text, { target: { value: "x".repeat(21) } });
  expect(screen.getByText("Take out 1 character to save it.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();

  fireEvent.change(text, { target: { value: "Be brief." } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(saved).toEqual([{ body: "Be brief.", base_revision_id: "r1" }]);
  });
});

it("asks which to keep when it was saved elsewhere meanwhile", async () => {
  const { soul, saved } = show();
  fireEvent.change(await field(), { target: { value: "Be brief." } });
  Object.assign(soul, { body: "Be kind.", revision_id: "r9" });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("region", { name: "Saved since" })).toHaveTextContent("Be kind.");
  fireEvent.click(screen.getByRole("button", { name: "Keep mine" }));
  await waitFor(() => {
    expect(saved.at(-1)).toEqual({ body: "Be brief.", base_revision_id: "r9" });
  });
  await waitFor(() => {
    expect(screen.queryByRole("region", { name: "Saved since" })).toBeNull();
  });
  expect(await field()).toHaveValue("Be brief.");
});
