import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import type { Automation } from "@/routes/automations/data";
import { renderAt } from "@/test/app";
import { fakeModels, modelAnswers } from "@/test/fake-models";
import { FakeEventSource, fakeEventSource, serve, type Sent } from "@/test/fakes";

// Thursday 17/12/26, 10:00
const NOW = new Date("2026-12-17T10:00:00Z");

function automation(more: Partial<Automation> & Pick<Automation, "name">): Automation {
  return {
    kind: "routine",
    group: "later",
    routine: null,
    condition_id: null,
    reminder_id: null,
    follow_id: null,
    item_id: null,
    space_id: null,
    next_at: null,
    last_result: null,
    paused: null,
    cost: 0,
    runs: [],
    uses: [],
    repairs: [],
    ...more,
  };
}

const INVOICES = automation({
  name: "The invoice check",
  routine: "invoices.check",
  group: "today",
  next_at: "2026-12-17T14:00:00Z",
  cost: 1.2,
});
const NEWSLETTER = automation({
  name: "The newsletter",
  routine: "newsletter.read",
  group: "not_on_yet",
});
const BANK = automation({
  name: "Call the bank",
  kind: "reminder",
  reminder_id: "r1",
  item_id: "i1",
  space_id: "p",
  next_at: "2026-12-18T14:30:00Z",
});

type Space = Schemas["SpaceListed"];
const space = (id: string, name: string): Space => ({
  id,
  name,
  created_at: "2026-12-01T00:00:00Z",
  holds: { tasks: 0, projects: 0, goals: 0, objectives: 0, follow_ups: 0 },
  paused: null,
});

/** A Jess holding these automations and spaces, which a test changes as another device would. */
function jess(automations: Automation[]) {
  const state = { automations, spaces: [space("w", "Work"), space("p", "Personal")] };
  const posted: [string, unknown][] = [];
  const written = (summary: string, id: string | null = "c1") =>
    Response.json({ change_set_id: id, summary, value: null });
  const post = (summary: string, id?: string | null) => (url: URL, sent: Sent) => {
    posted.push([url.pathname, sent.body]);
    return written(summary, id);
  };
  const models = fakeModels();
  serve({
    ...modelAnswers(models),
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, region_override: "GB" }),
    "GET /api/spaces": () => Response.json(state.spaces),
    "GET /api/automations": () => Response.json(state.automations),
    "POST /api/automations/routines/*/pause": post("The invoice check is paused until Thu 24/12"),
    "POST /api/automations/routines/*/run-now": post(
      "Trying the newsletter once. It goes on if it works",
      null,
    ),
    "POST /api/spaces/*/pause": post(
      "Personal is paused until Thu 24/12. Your reminders still come.",
    ),
    "POST /api/spaces/*/resume": post("Resumed Personal"),
    "POST /api/activity/c1/undo": post("Undid it"),
    "POST /api/runs/*/stop": (url) => {
      posted.push([url.pathname, undefined]);
      return Response.json({ id: "r1", status: "stopped" });
    },
  });
  return { state, models, posted };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const row = (name: string) => screen.getByRole("button", { name: new RegExp(name) });

describe("Automations", () => {
  it("lists them in their groups beside the first, and filters by kind", async () => {
    const { models } = jess([INVOICES, BANK, NEWSLETTER]);
    renderAt("/automations");

    const pane = await screen.findByRole("region", { name: "The invoice check" });
    expect(within(pane).getByRole("button", { name: "Skip next" })).toBeInTheDocument();
    expect(screen.getByText("3 waiting. $1.20 this month.")).toBeInTheDocument();
    expect(screen.getByText("Not on yet")).toBeInTheDocument();
    expect(within(pane).getByText("$1.20 this month")).toBeInTheDocument();
    const most = await within(pane).findByLabelText(/^Most a month for The invoice check/);
    fireEvent.change(most, { target: { value: "3" } });
    fireEvent.blur(most);
    await waitFor(() => {
      expect(models.writes).toEqual([
        ["PUT /api/costs/limits", { target: { routine: "invoices.check" }, amount: 3 }],
      ]);
    });

    fireEvent.click(screen.getByRole("button", { name: "Reminders" }));
    expect(screen.queryByRole("button", { name: /The newsletter/ })).toBeNull();
    const reminder = await screen.findByRole("region", { name: "Call the bank" });
    expect(within(reminder).getByText("Always on")).toBeInTheDocument();
  });

  it("links what it uses to its page in the Brain", async () => {
    const uses: Automation["uses"] = [
      { kind: "script", name: "invoice_check" },
      { kind: "skill", name: "write-a-quote" },
    ];
    jess([{ ...INVOICES, uses }, BANK]);
    renderAt("/automations");

    const pane = await screen.findByRole("region", { name: "The invoice check" });
    const hrefOf = (name: string) =>
      new URL(within(pane).getByRole<HTMLAnchorElement>("link", { name }).href).searchParams;
    expect(hrefOf("Invoice check").get("open")).toBe("scripts/invoice_check");
    expect(hrefOf("Write a quote").get("open")).toBe("skills/write-a-quote");
    expect(within(pane).queryByText("Built in")).not.toBeInTheDocument();

    fireEvent.click(row("Call the bank"));
    const reminder = await screen.findByRole("region", { name: "Call the bank" });
    expect(within(reminder).getByText("Built in")).toBeInTheDocument();
  });

  it("says what a reminder waits for, and that it can't be read", async () => {
    const waits = { said: "Dentist ends", untrusted: true, unread: true };
    jess([{ ...BANK, waits }]);
    renderAt("/automations");

    const pane = await screen.findByRole("region", { name: "Call the bank" });
    expect(pane).toHaveTextContent(
      /when Dentist ends, or .* at the latest\. I can't read it right/,
    );
  });

  it("says what it does when nobody answers, and gives it no pause of its own", async () => {
    const floor = automation({
      name: "The floor",
      kind: "follow_up",
      follow_id: "f1",
      next_at: "2026-12-18T09:00:00Z",
      waits: { said: "ada@example.com answers “The floor”", untrusted: true, unread: false },
    });
    jess([floor]);
    renderAt("/automations");
    const pane = await screen.findByRole("region", { name: "The floor" });
    expect(pane).toHaveTextContent("If none comes, I put an email that asks again in your Inbox");
    expect(within(pane).queryByRole("button", { name: "Pause" })).toBeNull();
  });

  it("stops the one that runs", async () => {
    const run = {
      id: "r1",
      status: "running" as const,
      trigger: "wake" as const,
      started_at: "2026-12-17T09:59:00Z",
      finished_at: null,
      late_for: null,
      output: null,
      result: null,
      cost: 0,
      models: [],
    };
    const { posted } = jess([{ ...INVOICES, group: "running_now", runs: [run] }]);
    renderAt("/automations");
    fireEvent.click(await screen.findByRole("button", { name: "Stop this" }));
    expect(await screen.findByText("Stopped")).toBeInTheDocument();
    expect(posted).toEqual([["/api/runs/r1/stop", undefined]]);
  });

  it("pauses one until a day, with Undo, and a try says what it did with no Undo", async () => {
    const { posted } = jess([INVOICES, NEWSLETTER]);
    renderAt("/automations");
    const pane = await screen.findByRole("region", { name: "The invoice check" });

    fireEvent.click(within(pane).getByRole("button", { name: "Pause" }));
    fireEvent.change(screen.getByLabelText("Or until"), { target: { value: "2026-12-24" } });
    fireEvent.click(screen.getByRole("button", { name: "Pause until then" }));
    expect(await screen.findByRole("status")).toHaveTextContent("paused until Thu 24/12");
    fireEvent.click(within(screen.getByRole("status")).getByRole("button", { name: /Undo/ }));
    expect(await screen.findByText("Undid it")).toBeInTheDocument();

    fireEvent.click(row("The newsletter"));
    fireEvent.click(await screen.findByRole("button", { name: "Try it now" }));
    await screen.findByText(/Trying the newsletter once/);
    expect(within(screen.getByRole("status")).queryByRole("button")).toBeNull();
    expect(posted.map(([path]) => path)).toEqual([
      "/api/automations/routines/invoices.check/pause",
      "/api/activity/c1/undo",
      "/api/automations/routines/newsletter.read/run-now",
    ]);
    expect(posted[0]?.[1]).toEqual({ until: "2026-12-24" });
  });

  it("moves a routine paused on another device to Paused, live", async () => {
    const { state } = jess([INVOICES]);
    renderAt("/automations");
    await screen.findByRole("region", { name: "The invoice check" });

    state.automations = [
      { ...INVOICES, group: "paused", paused: { by: "itself", until: "2026-12-24T00:00:00Z" } },
    ];
    act(() => {
      FakeEventSource.latest().emit("changed", { tables: ["change_sets", "routines"] });
    });

    expect(await screen.findByRole("button", { name: "Resume" })).toBeInTheDocument();
    expect(screen.getByText("Paused")).toBeInTheDocument();
    expect(row("The invoice check")).toHaveTextContent("Until Thu 24/12");
  });

  it("pauses a space, then says so on top with Resume", async () => {
    const { state, posted } = jess([INVOICES, BANK]);
    renderAt("/automations");
    fireEvent.click(await screen.findByRole("button", { name: "Pause a space" }));
    const card = screen.getByRole("form", { name: "Pause everything in a space" });
    fireEvent.click(within(card).getByRole("button", { name: "Personal" }));
    expect(card).toHaveTextContent("Work goes on as usual.");
    state.spaces = [space("w", "Work"), { ...space("p", "Personal"), paused: { until: null } }];
    fireEvent.click(within(card).getByRole("button", { name: "Until I resume" }));

    expect(await screen.findByRole("heading", { name: "Personal is paused" })).toBeInTheDocument();
    expect(screen.getByText(/^Until you resume it\. /)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Resume Personal" }));
    expect(await screen.findByText("Resumed Personal")).toBeInTheDocument();
    expect(posted.map(([path]) => path)).toEqual(["/api/spaces/p/pause", "/api/spaces/p/resume"]);
    expect(posted[0]?.[1]).toEqual({ until: null });
  });

  it("reconnects the account a failed routine needs, in place of running it again", async () => {
    const broken = { id: "g1", name: "Google, work account", problem: "client_refused" } as const;
    jess([{ ...INVOICES, group: "failed", account: broken }]);
    const { router } = renderAt("/automations");
    const pane = await screen.findByRole("region", { name: "The invoice check" });
    expect(within(pane).queryByRole("button", { name: "Run now" })).toBeNull();

    fireEvent.click(within(pane).getByRole("button", { name: "Reconnect Google" }));
    await waitFor(() => {
      expect(router.state.location.search).toEqual({
        sign_in: "client_refused",
        connection: "g1",
      });
    });
  });

  it("moves with j and k", async () => {
    jess([INVOICES, BANK, NEWSLETTER]);
    renderAt("/automations");
    await screen.findByRole("region", { name: "The invoice check" });

    act(() => {
      fireEvent.keyDown(document.body, { key: "j", code: "KeyJ" });
    });
    expect(await screen.findByRole("region", { name: "Call the bank" })).toBeInTheDocument();
    expect(row("Call the bank")).toHaveFocus();
    act(() => {
      fireEvent.keyDown(document.body, { key: "k", code: "KeyK" });
    });
    expect(await screen.findByRole("region", { name: "The invoice check" })).toBeInTheDocument();
  });
});
