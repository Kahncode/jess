import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { updatingEnded } from "@/lib/updating";
import type { Entry } from "@/routes/activity/data";
import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";

// Thursday 17/12/26, noon
const NOW = new Date("2026-12-17T12:00:00Z");

function entry(id: string, summary: string, at: string, more: Partial<Entry> = {}): Entry {
  return {
    id,
    created_at: at,
    actor: "jess",
    summary,
    space_id: null,
    failure: null,
    undoes: null,
    changes: [],
    undo: "not_undoable",
    changed_since: [],
    notified: [],
    own_changes: [],
    ...more,
  };
}

const SPACE = { table: "spaces", name: "Office", before: null, after: {} } as const;
const ENTRIES = [
  entry("e1", 'Added the space "Work"', "2026-12-17T10:32:00Z", {
    undo: "available",
    changes: [{ ...SPACE, row_id: "s1", kind: "added" }],
  }),
  entry("e2", 'Renamed the space "Home"', "2026-12-17T09:12:00Z", {
    actor: "you",
    undo: "changed_since",
    changes: [{ ...SPACE, row_id: "s2", kind: "changed" }],
    changed_since: [{ table: "spaces", row_id: "s2", state: "changed", columns: ["name"] }],
  }),
  entry("e3", "Couldn't read the calendar", "2026-12-16T06:10:00Z", { failure: "Signed out" }),
];

const asked: URL[] = [];
const page = (entries: Entry[]) => Response.json({ entries, next_before: null });

function api(
  undo: () => Response = () =>
    Response.json({ change_set_id: "u1", summary: "Undid it", value: null }),
) {
  asked.length = 0;
  return serve({
    "GET /api/session": () => Response.json({ id: "s" }),
    "GET /api/settings": () => Response.json({ shortcuts: {}, locale: navigator.language }),
    "GET /api/spaces": () =>
      Response.json([{ id: "w", name: "Work", created_at: "2026-12-01T00:00:00Z" }]),
    "GET /api/agents": () => Response.json([{ id: "k1", name: "Codex" }]),
    "GET /api/activity": (url) => {
      asked.push(url);
      return page(url.searchParams.getAll("actor").includes("you") ? ENTRIES.slice(1, 2) : ENTRIES);
    },
    "POST /api/activity/e1/undo": undo,
  });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  updatingEnded();
});

const row = (name: string) => screen.getByRole("button", { name: new RegExp(name) });

const why = (by: Schemas["WhyCould"]["by"], more: Partial<Schemas["WhyCould"]> = {}) => ({
  by,
  does: null,
  space: null,
  recipient: null,
  rule_id: null,
  chat_id: null,
  at: null,
  routine: null,
  ...more,
});
const MOVE = { does: "move events with guests", space: "Work" };

describe("Activity", () => {
  it("opens on what Jess did, by day, with the newest open beside it", async () => {
    api();
    renderAt("/activity");

    expect(
      await screen.findByRole("heading", { name: 'Added the space "Work"', level: 2 }),
    ).toBeInTheDocument();
    // The day's label, not the Today tab
    expect(screen.getByText("Today", { selector: ".label" })).toBeInTheDocument();
    expect(screen.getByText("Yesterday")).toBeInTheDocument();
    expect(row("Couldn't read the calendar")).toHaveTextContent("Failed");
    expect(asked[0]?.searchParams.getAll("actor")).toEqual(["jess", "system"]);
  });

  it("shows what you did one filter away, and the space chosen here, also after a reload", async () => {
    api();
    const first = renderAt("/activity");
    fireEvent.click(await screen.findByRole("button", { name: "You" }));
    fireEvent.click(await screen.findByRole("button", { name: "Work" }));
    expect(await screen.findByRole("heading", { name: /Renamed/, level: 2 })).toBeInTheDocument();
    expect(asked.at(-1)?.searchParams.get("space_id")).toBe("w");
    first.unmount();

    renderAt("/activity");
    expect(await screen.findByRole("button", { name: "Work" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(asked.at(-1)?.searchParams.get("space_id")).toBe("w");
  });

  it("shows what one agent did, from its key's address, until that is cleared", async () => {
    api();
    const { router } = renderAt("/activity?agent=k1");
    fireEvent.click(await screen.findByRole("button", { name: /^Couldn't read/ }));
    await waitFor(() => {
      expect(router.state.location.search).toEqual({ agent: "k1", open: "e3" });
    });
    expect(asked.at(-1)?.searchParams.get("agent_key_id")).toBe("k1");
    expect(asked.at(-1)?.searchParams.getAll("actor")).toEqual(["agent"]);

    fireEvent.click(await screen.findByRole("button", { name: "Only Codex" }));
    await waitFor(() => {
      expect(asked.at(-1)?.searchParams.has("agent_key_id")).toBe(false);
    });
    expect(asked.at(-1)?.searchParams.getAll("actor")).toEqual(["agent"]);
  });

  it("undoes an entry from its pane; one changed since offers no Undo and says what changed", async () => {
    const fetch = api();
    renderAt("/activity");
    const pane = await screen.findByRole("region", { name: 'Added the space "Work"' });
    fireEvent.click(within(pane).getByRole("button", { name: "Undo" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Undid it");
    expect(fetch).toHaveBeenCalledWith(expect.objectContaining({ method: "POST" }));

    fireEvent.click(row("Renamed"));
    const changed = await screen.findByRole("region", { name: /Renamed/ });
    expect(within(changed).queryByRole("button", { name: "Undo" })).toBeNull();
    expect(changed).toHaveTextContent(`"Office" changed since, so it can't be undone.`);
  });

  it("says why a notification came, for each thing it told you of, with its card", async () => {
    const told: Entry["notified"][number] = {
      id: "n1",
      kind: "decision",
      state: "sent",
      reason: "before_check_in",
      why: "It had to be decided by 18:00, before your check-in at 19:00.",
      title: "Dentist?",
      opens: "/inbox?open=c1",
      decision_id: "c1",
      can_less: true,
      devices: [],
      shown_on: [],
      created_at: "2026-12-17T11:00:00Z",
      sent_at: "2026-12-17T11:00:00Z",
    };
    serve({
      "GET /api/session": () => Response.json({ id: "s" }),
      "GET /api/activity": () =>
        page([
          entry("e9", "Notified you: Dentist?", "2026-12-17T11:00:00Z", {
            notified: [told, { ...told, id: "n2", title: "Your wrap", decision_id: null }],
          }),
        ]),
    });
    renderAt("/activity");
    const why = await screen.findByRole("region", { name: "Why I notified you" });
    expect(within(why).getAllByText(told.why)).toHaveLength(2);
    expect(within(why).getByRole("link")).toHaveAttribute("href", "/inbox?open=c1");
  });

  it("says what it changed by itself, before and after, and opens its page", async () => {
    const own = {
      kind: "skill",
      names: ["write-a-quote"],
      source: "fix",
      why: "You said twice that my quotes were too long",
      different: "",
      before: "Three options",
      after: "One price",
    } as const;
    serve({
      "GET /api/session": () => Response.json({ id: "s" }),
      "GET /api/settings": () => Response.json({ shortcuts: {}, locale: navigator.language }),
      "GET /api/spaces": () => Response.json([]),
      "GET /api/agents": () => Response.json([]),
      "GET /api/activity": () =>
        page([
          entry("e9", "Changed how I write quotes", "2026-12-17T09:31:00Z", {
            undo: "available",
            own_changes: [{ ...own, names: [...own.names] }],
          }),
        ]),
    });
    const { router } = renderAt("/activity");
    const pane = await screen.findByRole("region", { name: "Changed how I write quotes" });
    expect(pane).toHaveTextContent(/too longBeforeThree optionsNowOne price/);
    fireEvent.click(within(pane).getByRole("button", { name: "Open the skill" }));
    await waitFor(() => {
      expect(router.state.location.search).toEqual({ open: "skills/write-a-quote" });
    });
  });

  it("moves with j and k, and not while typing in the search", async () => {
    api();
    renderAt("/activity");
    await screen.findByRole("region", { name: 'Added the space "Work"' });

    act(() => {
      fireEvent.keyDown(document.body, { key: "j", code: "KeyJ" });
    });
    expect(await screen.findByRole("region", { name: /Renamed/ })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("searchbox", { name: "Search activity" }), {
      key: "k",
      code: "KeyK",
    });
    expect(row("Renamed")).toHaveAttribute("aria-current", "true");
  });

  it("says Jess is updating when a change is refused for it", async () => {
    const updating = () =>
      Response.json({ error: "updating" }, { status: 503, headers: { "Retry-After": "60" } });
    api(updating);
    renderAt("/activity");
    const pane = await screen.findByRole("region", { name: 'Added the space "Work"' });
    fireEvent.click(within(pane).getByRole("button", { name: "Undo" }));

    expect(await screen.findByText(/I'm updating, back shortly/)).toBeInTheDocument();
    expect(
      screen.getByText("I'm updating, so nothing can be undone until I'm back."),
    ).toBeInTheDocument();
  });

  it.each([
    [
      why("rule", { ...MOVE, rule_id: "r1" }),
      "You let me move events with guests in Work. Change that",
      "/settings/what-i-can-do-alone?open=r1",
    ],
    [
      why("rule", { ...MOVE, recipient: null }),
      "You let me move events with guests in Work. You took that back since.",
      null,
    ],
    [
      why("message", { chat_id: "c1" }),
      "You asked me to in a chat. Open the chat",
      "/chats?open=c1",
    ],
    [
      why("agent", { agent: "Codex", chat_id: "c1" }),
      "Codex asked me to in a chat, with its own key. Open the chat",
      "/chats?open=c1",
    ],
    [why("routine", { routine: "The morning brief" }), "one of your routines", null],
    [why("itself"), "It reaches nobody but you.", null],
  ])("says why it could: %o", async (reason, words, address) => {
    const said = entry("e9", "Moved the review", "2026-12-17T10:00:00Z", { why: reason });
    serve({
      "GET /api/session": () => Response.json({ id: "s" }),
      "GET /api/settings": () => Response.json({ shortcuts: {}, locale: navigator.language }),
      "GET /api/spaces": () => Response.json([]),
      "GET /api/activity": () => page([said]),
    });
    renderAt("/activity");
    const pane = await screen.findByRole("region", { name: "Moved the review" });
    const because = within(pane).getByText("Why I could").nextElementSibling;
    expect(because).toHaveTextContent(words);
    const link = because?.querySelector("a")?.getAttribute("href") ?? null;
    expect(link).toBe(address);
  });
});
