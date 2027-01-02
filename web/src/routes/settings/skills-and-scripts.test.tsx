import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Draft, Service, Skill } from "@/routes/library/data";
import { renderAt } from "@/test/app";
import { fakeSettings, secret } from "@/test/fake-settings";
import { type Answer, fakeEventSource } from "@/test/fakes";

const AT = "2026-12-15T12:00:00Z";

const draft = (id: string, more: Partial<Draft>): Draft => ({
  id,
  kind: "skill",
  names: [],
  paths: [],
  why: "",
  different: "",
  before: "",
  after: "",
  from_outside: false,
  of_release: false,
  of_fix: false,
  space_id: null,
  created_at: AT,
  ...more,
});

const skill = (name: string, more: Partial<Skill> = {}): Skill => ({
  name,
  description: "",
  failing: false,
  last_used: null,
  locked: false,
  parked: false,
  pinned: false,
  problem: null,
  routines: [],
  scripts: [],
  space_id: null,
  ...more,
});

const service = (host: string, more: Partial<Service> = {}): Service => ({
  host,
  allowed_at: AT,
  key: null,
  stops: [],
  ...more,
});

interface Library {
  drafts: Draft[];
  services: Service[];
  skills: Skill[];
}

/** Settings of a Jess holding these, and what it was sent. */
function show(held: Partial<Library> = {}, more: Record<string, Answer> = {}) {
  const library: Library = { drafts: [], services: [], skills: [], ...held };
  const writes: [string, unknown][] = [];
  const write =
    (change: (url: URL, body: unknown) => void): Answer =>
    (url, { body }) => {
      writes.push([url.pathname, body]);
      change(url, body);
      return Response.json({ change_set_id: "c1", summary: "Changed it", value: null });
    };
  const secrets = [
    { ...secret("k1", "Parcels key"), allowed_hosts: ["api.parcels.example"], saved_at: AT },
  ];
  const settings = fakeSettings(
    {
      settings: { shortcuts: {}, region_override: "GB", upkeep: "weekly", looks_back: true },
      secrets,
    },
    undefined,
    {
      "GET /api/library/drafts": () => Response.json(library.drafts),
      "GET /api/library/services": () => Response.json(library.services),
      "GET /api/library/skills": () => Response.json(library.skills),
      "GET /api/library/scripts": () =>
        Response.json([{ name: "invoice_check", description: "", in_use: true }]),
      "POST /api/library/drafts/*/use": write((url) => {
        library.drafts = library.drafts.filter(({ id }) => id !== url.pathname.split("/")[4]);
      }),
      "POST /api/library/services/take-back": write((_, body) => {
        const { host } = body as { host: string };
        library.services = library.services.filter((each) => each.host !== host);
      }),
      "POST /api/library/skills/*/bring-back": write((url) => {
        const name = url.pathname.split("/")[4];
        library.skills = library.skills.map((each) =>
          each.name === name ? { ...each, parked: false } : each,
        );
      }),
      ...more,
    },
  );
  return { ...renderAt("/settings/skills-and-scripts"), writes, sent: settings.writes };
}

const section = (name: string) => screen.findByRole("region", { name });
const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("names the scripts that stop before it takes a service back", async () => {
  const ledgerly = service("api.ledgerly.example", { stops: ["invoice_check", "parcel_tracker"] });
  const { writes } = show({ services: [ledgerly, service("api.unused.example")] });
  const services = within(await section("Services scripts may use"));
  expect(services.getByText("api.ledgerly.example").closest(".line")).toHaveTextContent(
    "Allowed on 15/12/26",
  );

  press("Take back api.unused.example");
  expect(services.getByText("No script needs it now.")).toBeInTheDocument();
  press("Leave it");
  press("Take back api.ledgerly.example");
  expect(
    services.getByText("Invoice check and Parcel tracker stop until you allow it again."),
  ).toBeInTheDocument();
  expect(writes).toEqual([]);

  press("Take it back");
  await waitFor(() => {
    expect(services.queryByText("api.ledgerly.example")).not.toBeInTheDocument();
  });
  expect(writes).toEqual([["/api/library/services/take-back", { host: "api.ledgerly.example" }]]);
  expect(screen.getByText("Scripts no longer reach api.ledgerly.example")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Undo/ })).toBeInTheDocument();
});

it("says why a service wasn't taken back, and keeps it", async () => {
  show(
    { services: [service("api.ledgerly.example")] },
    {
      "POST /api/library/services/take-back": () =>
        Response.json({ error: "key_for_host" }, { status: 409 }),
    },
  );
  await section("Services scripts may use");
  press("Take back api.ledgerly.example");
  press("Take it back");
  expect(await screen.findByRole("alert")).toHaveTextContent("Delete the key first");
  expect(screen.getByText("api.ledgerly.example")).toBeInTheDocument();
});

it("sends you to the key that allows a service, in place of Take back", async () => {
  const { router } = show({
    services: [service("api.parcels.example", { allowed_at: null, key: "Parcels key" })],
  });
  expect(await screen.findByText(/With a key you saved, 15\/12\/26/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Take back/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("link", { name: "Parcels key" }));
  await waitFor(() => {
    expect(router.state.location.href).toBe("/settings/connections?open=k1");
  });
});

it("brings a parked skill back, and counts them all", async () => {
  const parked = skill("plan-a-move", { parked: true, last_used: "2026-08-03T12:00:00Z" });
  const { writes } = show({ skills: [parked, skill("write-a-quote")] });
  const place = await section("Parked");
  expect(place).toHaveTextContent("Plan a moveA skill, last used 03/08/26");
  expect(place).not.toHaveTextContent("Write a quote");
  expect(await screen.findByText(/All of them are in the/)).toHaveTextContent(
    "All of them are in the Brain: 2 skills, 1 script.",
  );

  press("Bring back: Plan a move");
  expect(await within(place).findByText("Nothing is parked.")).toBeInTheDocument();
  expect(writes.map(([path]) => path)).toEqual(["/api/library/skills/plan-a-move/bring-back"]);
});

it("changes how often it keeps things in order, and whether it learns from your work", async () => {
  const { sent } = show();
  const place = within(await section("Keeping things in order"));
  expect(place.getByText(/Early on Sundays/)).toBeInTheDocument();
  press("Monthly");
  expect(await place.findByText(/first Sunday of the month/)).toBeInTheDocument();
  const learn = within(place.getByRole("group", { name: "Learn from our work" }));
  fireEvent.click(learn.getByRole("button", { name: "Off" }));
  await waitFor(() => {
    expect(sent.map(([, body]) => body)).toEqual([{ upkeep: "monthly" }, { looks_back: false }]);
  });
});

it("opens a waiting change on its page in the Brain", async () => {
  const { router } = show({
    drafts: [
      draft("d1", { names: ["write-a-quote"], from_outside: true }),
      draft("d2", { kind: "script", names: ["invoice_check", "parcel_tracker"] }),
      draft("d3", { names: ["write-a-theme"], of_release: true }),
    ],
  });
  const waiting = await section("Waiting for you");
  expect(waiting).toHaveTextContent(/Write a quoteA skill\. Learned from someone else's words/);
  expect(waiting).toHaveTextContent(/Invoice check, and 1 moreA script\. It would do something/);
  expect(waiting).toHaveTextContent(/Write a themeA skill that came with me\. You and the update/);

  press("Open: Invoice check");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/brain");
  });
  expect(router.state.location.search).toEqual({ open: "scripts/invoice_check" });
});

it("answers here a change to what scripts share, with what would be different, as plain text", async () => {
  const why = '<img src="x" onerror="alert(1)"> **Read** dates once';
  const said = { different: "Dates read one way", before: "3/4 is March", after: "3/4 is April" };
  const { writes } = show({ drafts: [draft("d1", { kind: "script", why, ...said })] });
  const waiting = await section("Waiting for you");
  expect(within(waiting).getByText(why)).toBeInTheDocument();
  expect(waiting.querySelector("img, strong")).toBeNull();
  expect(waiting).toHaveTextContent("Dates read one wayNow3/4 is MarchWith the change3/4 is April");

  press(`Use it: ${why}`);
  expect(await within(waiting).findByText("Nothing waits for you.")).toBeInTheDocument();
  expect(writes.map(([path]) => path)).toEqual(["/api/library/drafts/d1/use"]);
});
