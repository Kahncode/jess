import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useCallback } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { Formatter } from "@/lib/format";
import { FormatContext } from "@/shell/format";
import { connectLive } from "@/shell/live";
import { UndoProvider } from "@/shell/undo";
import { leftOut, planResult, planRun, planView, runningRun } from "@/test/fake-plan";
import { type Answer, FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { rule } from "@/test/fake-schedule";
import { LeftOutPane } from "./left-out";
import { ReplannedPane } from "./replanned";
import { PlanTools } from "./tools";
import { usePlan } from "./use-plan";

// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);
const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 11, day, hour, minute).toISOString();
const when = (day: number, hour: number) => ({
  starts_at: at(day, hour),
  ends_at: at(day, hour + 1),
});

const planned = vi.fn();
let closeLive: () => void = () => undefined;

function Harness({ pane }: { pane: "left" | "replanned" }) {
  const onPlanned = useCallback(() => {
    planned();
  }, []);
  const planning = usePlan({ onPlanned });
  return (
    <>
      <PlanTools planning={planning} stopped={null} empty={false} onLeft={() => undefined} />
      <p data-testid="problem">{planning.problem}</p>
      {pane === "left" ? <LeftOutPane /> : <ReplannedPane planning={planning} />}
    </>
  );
}

/** The panes with a stateful plan: a test changes `held.plan`, as Jess would. */
function show(
  plan: Schemas["PlanView"],
  answers: (held: { plan: Schemas["PlanView"] }) => Record<string, Answer> = () => ({}),
  pane: "left" | "replanned" = "left",
) {
  const held = { plan };
  serve({
    "GET /api/plan": () => Response.json(held.plan),
    "GET /api/rules": () =>
      Response.json([
        { ...rule("evening", { kind: "no_go", days: null, starts: "18:00:00", ends: "22:00:00" }) },
      ]),
    "GET /api/windows": () => Response.json([]),
    ...answers(held),
  });
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  closeLive = connectLive(queryClient, { onRefused: () => undefined });
  const root = createRootRoute();
  const home = createRoute({
    getParentRoute: () => root,
    path: "/",
    component: () => <Harness pane={pane} />,
  });
  const router = createRouter({
    routeTree: root.addChildren([home]),
    history: createMemoryHistory({ initialEntries: ["/"] }),
  });
  render(
    <QueryClientProvider client={queryClient}>
      <FormatContext value={new Formatter("en-GB")}>
        <UndoProvider>
          <RouterProvider router={router as never} />
        </UndoProvider>
      </FormatContext>
    </QueryClientProvider>,
  );
  return held;
}

const tell = () => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["plan_runs"] });
  });
};
const written = (id: string) =>
  Response.json({ change_set_id: id, summary: "Done", value: { id: "x" } });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  planned.mockClear();
});

afterEach(() => {
  closeLive();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows a replan started elsewhere, then what it did with one undo", async () => {
  const undone = vi.fn();
  const held = show(
    planView({ last: planRun({ id: "run-0" }) }),
    (it) => ({
      "POST /api/activity/plan-1/undo": () => {
        undone();
        it.plan = planView({ last: planRun({ undone: true }) });
        return written("undo");
      },
    }),
    "replanned",
  );
  expect(await screen.findByRole("button", { name: "Replan" })).toBeEnabled();

  held.plan = { ...held.plan, running: runningRun() };
  tell();
  expect(await screen.findByRole("button", { name: "Planning…" })).toBeDisabled();
  expect(planned).not.toHaveBeenCalled();

  const slides = { block_id: "b1", item_id: "i1", title: "Slides", why: "priority", late: false };
  const quote = { ...slides, block_id: "b2", item_id: "i2", title: "Quote" };
  const google = { item_id: "i3", title: "Boiler quotes", deleted: false };
  held.plan = planView({
    last: planRun({
      result: planResult({
        moved: [{ ...slides, why: "priority", was: when(17, 9), now: when(18, 14) }],
        added: [{ ...quote, why: "priority", now: when(17, 10) }],
        changed_in_google: [{ ...google, was: when(17, 9), now: when(19, 10) }],
      }),
    }),
  });
  tell();
  expect(await screen.findByText("I moved 1 block and added 1.")).toBeInTheDocument();
  expect(screen.getByText(/to Saturday 10:00 yourself, so I left it there/)).toBeInTheDocument();
  expect(screen.getByText("Slides").closest("li")).toHaveTextContent("Thu 09:00");
  expect(planned).toHaveBeenCalledOnce();

  fireEvent.click(screen.getByRole("button", { name: "Undo the plan" }));
  expect(await screen.findByText(/You undid this plan/)).toBeInTheDocument();
  expect(undone).toHaveBeenCalledOnce();
});

it("says why a replan planned nothing, and forgets it at the next one", async () => {
  let runs = 0;
  const unread = [{ account: "me@example.org", calendar: "Work", problem: "unreachable" as const }];
  const held = show(planView(), (it) => ({
    "POST /api/plan/replan": () => {
      runs += 1;
      it.plan = { ...it.plan, running: runningRun({ id: `run-${String(runs)}` }) };
      return Response.json(it.plan.running, { status: 202 });
    },
  }));
  fireEvent.click(await screen.findByRole("button", { name: "Replan" }));
  expect(await screen.findByRole("button", { name: "Planning…" })).toBeDisabled();

  const refusal = { why: "calendar_unread" as const, unread, left: [], detail: "" };
  const refused = planRun({ status: "refused", result: null, change_set_id: null, refusal });
  held.plan = planView({ last: refused });
  tell();
  const problem = screen.getByTestId("problem");
  await waitFor(() => {
    expect(problem).toHaveTextContent("I can't read your Work calendar, so I planned nothing.");
  });

  fireEvent.click(screen.getByRole("button", { name: "Replan" }));
  await waitFor(() => {
    expect(problem).toBeEmptyDOMElement();
  });
  await screen.findByRole("button", { name: "Planning…" });
  // Its job died: it is neither under way nor the last that ended
  held.plan = planView({ last: refused });
  tell();
  await waitFor(() => {
    expect(problem).toHaveTextContent("Planning was cut short");
  });
  expect(planned).not.toHaveBeenCalled();
});

it.each([
  ["Move to next week", "POST /api/plan/items/Quote/next-week", undefined, "Moved to next week"],
  ["Drop it", "POST /api/items/Quote/drop", undefined, "Dropped"],
  ["45 min", "PATCH /api/items/Quote", { estimate_min: 45 }, /^Takes 45 min/],
])("%s settles a task in its place, and its Undo brings it back", async (way, path, body, said) => {
  const ways_out = ["next_week", "drop", "give_length"] as const;
  const all = [leftOut("Slides"), leftOut("Quote", { ways_out: [...ways_out] }), leftOut("Bank")];
  const sent = vi.fn();
  show(planView({ did_not_fit: all }), (it) => ({
    [path]: (_, request) => {
      sent(request.body);
      it.plan = planView({ did_not_fit: all.filter(({ title }) => title !== "Quote") });
      return written("way-1");
    },
    "POST /api/activity/way-1/undo": () => {
      it.plan = planView({ did_not_fit: all });
      return written("undo");
    },
  }));
  const quote = await screen.findByRole("group", { name: "Quote" });
  fireEvent.click(within(quote).getByRole("button", { name: way }));

  const undo = await screen.findByRole("button", { name: "Undo: Quote" });
  expect(sent).toHaveBeenCalledWith(body);
  expect(screen.getByText(said)).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "2 didn't fit" })).toBeInTheDocument();
  const rows = screen.getAllByRole("group", { name: /^(Slides|Quote|Bank)/ });
  expect(rows[1]).toBe(quote);
  expect(quote).toHaveFocus();

  fireEvent.click(undo);
  expect(await within(quote).findByRole("button", { name: way })).toBeEnabled();
  expect(screen.getByRole("heading", { name: "3 didn't fit" })).toBeInTheDocument();
});

it("follows an exception until it is planned, and says when its time was taken", async () => {
  const exception = { rule_id: "evening", starts_at: at(17, 18, 30) };
  const ways: Schemas["WayOutKind"][] = ["allow_exception", "next_week"];
  const quote = leftOut("Quote", { why: "rules", ways_out: ways, exception });
  let run = runningRun({ kind: "exception" });
  const sent = vi.fn();
  const held = show(planView({ did_not_fit: [quote] }), (it) => ({
    "POST /api/plan/exceptions": (_, request) => {
      sent(request.body);
      run = runningRun({ kind: "exception", id: run.id === "e1" ? "e2" : "e1" });
      return Response.json(run, { status: 202 });
    },
    "GET /api/plan/runs/*": () => Response.json(run),
    "POST /api/activity/way-1/undo": () => {
      it.plan = planView({ did_not_fit: [quote] });
      return written("undo");
    },
  }));
  const allow = () => screen.findByRole("button", { name: "Allow Thu 18:30" });
  expect(
    await screen.findByText(
      'Tomorrow 18:30 would do, but that breaks your rule "Nothing planned 18:00 to 22:00".',
    ),
  ).toBeInTheDocument();
  fireEvent.click(await allow());
  await waitFor(() => {
    expect(sent).toHaveBeenCalledWith({ item_id: "Quote", ...exception });
  });
  expect(await allow()).toBeDisabled();
  run = {
    ...run,
    status: "refused",
    refusal: { why: "no_longer_free", unread: [], left: [], detail: "" },
    finished_at: at(16, 12),
  };
  tell();
  expect(await screen.findByRole("alert")).toHaveTextContent("That time is taken now");

  fireEvent.click(await allow());
  await waitFor(() => {
    expect(sent).toHaveBeenCalledTimes(2);
  });
  held.plan = planView();
  run = planRun({ kind: "exception", id: "e2", change_set_id: "way-1" });
  tell();
  expect(await screen.findByText("Planned Thu 18:30, this once")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Undo: Quote" }));
  expect(await allow()).toBeEnabled();
});

it("says who can't be reached together, as their task's page does", async () => {
  const hours = { weekly: [], dates: [] };
  const people = ["Marta", "Tom"].map((name) => ({ id: name, name, time_zone: "UTC", hours }));
  const unmet = { one: ["person" as const], other: "person" as const, people };
  show(planView({ did_not_fit: [leftOut("Call them", { why: "not_allowed", unmet })] }));
  await screen.findByText("Marta and Tom have no time in common, so I haven't planned it.");
});
