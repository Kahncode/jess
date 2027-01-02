import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { planResult, planRun, planView } from "@/test/fake-plan";
import { rule } from "@/test/fake-schedule";
import { fakeEventSource, serve } from "@/test/fakes";
import { FakeItems } from "@/test/items";

// Wednesday 16/12/26
const NOW = new Date(2026, 11, 16, 12);
const THURSDAY = "2026-12-17";

const OVER: Schemas["DayOverLimit"] = {
  day: THURSDAY,
  rule_id: "day",
  minutes: 150,
  tasks: null,
  because: [{ item_id: "q", title: "Contoso quote", due: "2026-12-18", minutes: 330 }],
};
const LONG = planView({ over_limit: [OVER] });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("says why a day is long, keeps it to the limit, and brings it back with Undo", async () => {
  const held = { plan: LONG };
  const kept = planRun({ id: "run-9", keep_day: THURSDAY, result: planResult() });
  serve(
    new FakeItems().routes({
      "GET /api/calendar/events": () => Response.json({ events: [], blocks: [], calendars: [] }),
      "GET /api/rules": () => Response.json([rule("day", { kind: "limit_day", minutes: 360 })]),
      "GET /api/plan": () => Response.json(held.plan),
      "POST /api/plan/days/*/keep-to-limit": (url) => {
        expect(url.pathname).toContain(THURSDAY);
        held.plan = planView({ last: kept });
        return Response.json(kept, { status: 202 });
      },
      "POST /api/activity/plan-1/undo": () => {
        held.plan = { ...LONG, last: { ...kept, undone: true } };
        return Response.json({ change_set_id: "u", summary: "Undone", value: null });
      },
    }),
  );
  renderAt("/week");

  const notice = (await screen.findByText("Thursday is 8 h 30.")).closest<HTMLElement>(".p-notice");
  expect(notice).toHaveTextContent(
    '"Contoso quote" is due Friday and takes 5 h 30. The rest of the week stays within your 6 h a day.',
  );
  expect(screen.getByText("Overtime, 8 h 30")).toBeVisible();

  fireEvent.click(
    within(screen.getByRole("region", { name: "Details" })).getByRole("button", {
      name: "Keep it to 6 h",
    }),
  );
  expect(
    await screen.findByRole("heading", { name: "Thursday keeps to your limit" }),
  ).toBeVisible();
  expect(screen.queryByText("Overtime, 8 h 30")).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Undo the plan" }));
  await waitFor(() => {
    expect(screen.getByText("Overtime, 8 h 30")).toBeVisible();
  });
});
