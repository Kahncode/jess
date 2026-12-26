import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";
import { card } from "@/test/fake-jess";
import { fakeSettings, space } from "@/test/fake-settings";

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
    "GET /api/agreement/working": () =>
      Response.json({
        yours: { together: "", judging: "", revision_id: null },
        spaces: [],
        cap: 90,
      }),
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

const soulMeter = () => screen.getAllByRole("meter").at(-1);
const save = (at: number) => {
  const button = screen.getAllByRole("button", { name: "Save" }).at(at);
  if (button) fireEvent.click(button);
};
const field = () => screen.findByRole("textbox", { name: "Voice and character" });

it("says how full it is, and saves nothing over the most it holds", async () => {
  const { saved } = show();
  const text = await field();
  expect(soulMeter()).toHaveAttribute("aria-valuetext", "35% full");

  // Each is one character, as Jess counts them
  fireEvent.change(text, { target: { value: "🙂".repeat(20) } });
  expect(soulMeter()).toHaveAttribute("aria-valuetext", "100% full");
  expect(screen.getAllByRole("button", { name: "Save" }).at(-1)).toBeEnabled();
  fireEvent.change(text, { target: { value: "x".repeat(21) } });
  expect(screen.getByText("Take out 1 character to save it.")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Save" }).at(-1)).toBeDisabled();

  fireEvent.change(text, { target: { value: "Be brief." } });
  save(-1);
  await waitFor(() => {
    expect(saved).toEqual([{ body: "Be brief.", base_revision_id: "r1" }]);
  });
});

it("asks which to keep when it was saved elsewhere meanwhile", async () => {
  const { soul, saved } = show();
  fireEvent.change(await field(), { target: { value: "Be brief." } });
  Object.assign(soul, { body: "Be kind.", revision_id: "r9" });
  save(-1);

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

const NO_CALLS = card(
  "calls",
  {
    template: "choose",
    title: 'Make "No calls before 10:00" a schedule rule?',
    line: "Here I only read it.",
    options: [
      { key: "ask_first", label: "Yes, and ask me before breaking it", suggested: false },
      { key: "when_possible", label: "Yes, when it is possible", suggested: false },
      { key: "keep", label: "No, just keep it in mind", suggested: false },
    ],
  },
  {
    kind: "agreement.rule",
    matter_key: "agreement.rule:yours:abc",
    beside: {
      kind: "rule",
      parameters: { kind: "no_go", days: null, starts: "00:00:00", ends: "10:00:00" },
      applies_to: { space_id: null, item_id: null, mode: "call", name: null },
      instead_of: null,
    },
  },
);

/** A Jess that offers to make a line a rule once a page is saved. */
function showWorking() {
  const text = { together: "Ask me less.", judging: "Promises first.", revision_id: null };
  const working = { yours: text, spaces: [] as object[], cap: 40 };
  const sent: unknown[] = [];
  let open = [] as unknown[];
  fakeSettings({ spaces: [space("w", "Work"), space("p", "Personal")] }, undefined, {
    "GET /api/agreement/soul": () => Response.json({ body: "", revision_id: null, cap: 20 }),
    "GET /api/agreement/working": () => Response.json(working),
    "PUT /api/agreement/working": (_, { body }) => {
      sent.push(body);
      const { space_id, ...texts } = body as { space_id: string | null };
      if (space_id) working.spaces = [{ ...texts, space_id, revision_id: "s1" }];
      else {
        working.yours = { ...text, ...texts };
        open = [NO_CALLS];
      }
      return Response.json({ change_set_id: "c1", summary: "Changed it", value: working });
    },
    "GET /api/windows": () => Response.json([]),
    "GET /api/decisions": () => Response.json({ today: [], this_week: [], no_rush: open }),
    "POST /api/decisions/*/answer": (_, { body }) => {
      sent.push(body);
      open = [];
      const value = { card: { ...NO_CALLS, state: "answered" }, summary: "Added a rule" };
      return Response.json({ change_set_id: "c2", summary: "Added a rule", value });
    },
  });
  const { queryClient } = renderAt("/settings/how-to-work-with-me");
  return { sent, queryClient };
}

describe.each([
  ["a computer", false],
  ["a phone", true],
])("how to work with me, on %s", (_, phone) => {
  beforeEach(() => {
    if (phone)
      vi.stubGlobal("matchMedia", () => ({
        matches: true,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }));
  });

  it("saves both texts under one cap, and answers the card of a strict line", async () => {
    const { sent, queryClient } = showWorking();
    const judging = await screen.findByRole("textbox", { name: "How to judge my tasks" });
    // The first read of the Inbox is over: a change joins one still under way
    await waitFor(() => {
      expect(queryClient.getQueryData(["inbox"])).toBeDefined();
    });
    fireEvent.change(judging, { target: { value: "x".repeat(29) } });
    expect(screen.getByText("Take out 1 character to save it.")).toBeInTheDocument();
    fireEvent.change(judging, { target: { value: "No calls before 10:00" } });
    save(0);
    await waitFor(() => {
      expect(sent).toEqual([
        {
          together: "Ask me less.",
          judging: "No calls before 10:00",
          base_revision_id: null,
          space_id: null,
        },
      ]);
    });

    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["decisions"] });
    });
    expect(await screen.findByText(/^Never planned/)).toBeInTheDocument();
    expect(screen.getByText("Calls")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Yes, and ask me before/ }));
    await waitFor(() => {
      expect(sent.at(-1)).toMatchObject({ answer: { template: "choose", option: "ask_first" } });
    });
  });

  it("adds a page for a space", async () => {
    const { sent } = showWorking();
    fireEvent.click(await screen.findByRole("button", { name: "Add one for Work" }));
    expect(screen.queryByRole("button", { name: "Add one for Work" })).toBeNull();
    fireEvent.change(screen.getByRole("textbox", { name: "Working together in Work" }), {
      target: { value: "Ask me more." },
    });
    save(1);
    await waitFor(() => {
      expect(sent).toEqual([
        { together: "Ask me more.", judging: "", base_revision_id: null, space_id: "w" },
      ]);
    });
  });
});
