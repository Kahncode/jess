import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Repair } from "@/routes/automations/data";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { automationOf, own, review, routineAnswers } from "@/test/fake-routines";
import { FakeEventSource, fakeEventSource } from "@/test/fakes";

const repair = (more: Partial<Repair> = {}): Repair => ({
  id: "r1",
  does: "Finds the invoices in new mail.",
  state: "mending",
  tries: 1,
  broke_at: new Date(2026, 11, 17, 14).toISOString(),
  ended_at: null,
  decision_id: null,
  cost: 0.03,
  ...more,
});

/** A Jess whose only routine broke, as a test changes it. */
function broken(first: Repair) {
  const held = { repair: first };
  const routine = review({ shipped: null, name: "Invoices", parts: [own("a", "Sum up", "Do it")] });
  const fake = { routines: [routine], tried: { state: "shown", text: "", problem: null } } as const;
  const stuck = card(
    "stuck",
    {
      template: "choose",
      title: "I can't do one part of Invoices",
      line: "It is this part: finds the invoices.",
      options: [
        { key: "leave_out", label: "Leave this one out", suggested: false },
        { key: "try_again", label: "Try again", suggested: false },
        { key: "pause", label: "Pause", suggested: false },
      ],
    },
    { kind: "scripts.stuck" },
  );
  const other = card("other", {
    template: "confirm",
    title: "Go?",
    yes_label: "Go",
    no_label: "Stay",
  });
  const { state } = fakeJess([other], {
    ...routineAnswers({ ...fake, routines: [...fake.routines], refusals: [], writes: [] }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, region_override: "GB" }),
    "GET /api/spaces": () => Response.json([]),
    "GET /api/library/skills": () => Response.json([]),
    "GET /api/library/scripts": () => Response.json([]),
    "GET /api/automations": () =>
      Response.json([automationOf(routine, { repairs: [held.repair] })]),
  });
  const becomes = (more: Partial<Repair>, ...tables: string[]) => {
    held.repair = repair(more);
    act(() => {
      FakeEventSource.latest().emit("changed", { tables });
    });
  };
  return { state, stuck, becomes };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 17, 15) });
  fakeEventSource();
  localStorage.clear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("says that it is fixing it, live, and keeps what is written meanwhile", async () => {
  const { becomes } = broken(repair({ state: "ended", ended_at: repair().broke_at }));
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "In your words" }));
  fireEvent.change(screen.getByLabelText("What you want"), { target: { value: "Be brief" } });

  becomes({}, "script_repairs");
  expect(await screen.findByText("It broke at 14:00. I'm fixing it")).toBeInTheDocument();
  expect(screen.getByText("Fixing it, first try")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Run now" })).toBeNull();
  expect(screen.getByLabelText("What you want")).toHaveValue("Be brief");

  becomes({ state: "mended", tries: 2, ended_at: repair().broke_at }, "script_repairs");
  expect(await screen.findByText("Fixed it, second try")).toBeInTheDocument();
  expect(screen.queryByText(/I'm fixing it/)).toBeNull();
  expect(screen.getByLabelText("What you want")).toHaveValue("Be brief");
});

it("asks about one it couldn't fix with the Inbox's own card, answered in place", async () => {
  const { state, stuck, becomes } = broken(repair());
  renderAt("/automations");
  await screen.findByText("It broke at 14:00. I'm fixing it");
  // The Inbox was read once
  await screen.findAllByLabelText("1 waiting");
  state.open = [stuck];
  becomes(
    { state: "stuck", tries: 3, ended_at: repair().broke_at, decision_id: "stuck" },
    "script_repairs",
    "decisions",
  );
  const asked = within(
    await screen.findByRole("group", { name: "I can't do one part of Invoices" }),
  );
  expect(screen.getByText("Third try failed")).toBeInTheDocument();
  expect(asked.getAllByRole("button").map((each) => each.textContent)).toEqual([
    "Leave this one out",
    "Try again",
    "Pause",
  ]);
  fireEvent.click(asked.getByRole("button", { name: "Try again" }));
  await screen.findByText("Answered stuck");
  expect(state.posted[0]?.body.answer).toEqual({ template: "choose", option: "try_again" });
});
