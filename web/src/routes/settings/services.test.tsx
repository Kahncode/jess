import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeConnections } from "@/test/fake-connections";
import { fakeEventSource } from "@/test/fakes";
import { type Held, fakeSettings, space } from "@/test/fake-settings";

const KEY = "sk-typed-4f1d";
const PASTED = JSON.stringify({ mcpServers: { Ledger: { command: "uvx", args: ["ledger"] } } });

type Server = Schemas["ServerView"];
type Local = Schemas["LocalView"];

const LOCAL: Local = {
  ecosystem: "python",
  package: "ledger",
  version: "1.0",
  offered: null,
  hosts: ["api.example.com"],
  keys: [],
  variables: [],
  key_missed: false,
};

function tool(name: string, more: Partial<Schemas["ToolView"]> = {}): Schemas["ToolView"] {
  const as = { title: "", description: "", acts: false, deletes: false, on: true, differences: [] };
  return { id: name, name, state: "accepted", offered: null, ...as, ...more };
}

function server(local: Partial<Local> = {}, more: Partial<Server> = {}): Server {
  return {
    id: "s",
    space_id: "p",
    name: "Ledger",
    address: null,
    local: { ...LOCAL, ...local },
    api: null,
    transport: null,
    way: "local",
    key_header: "Authorization",
    key_prefix: "",
    only_you_write: false,
    links_only: false,
    health: "working",
    problem: null,
    broken_since: null,
    ends_at: null,
    tools: [tool("look")],
    secrets: [],
    ...more,
  };
}

/** Jess with one server, that each write leaves as `next` says. */
function fakeService(first: Server | null, next: Record<string, Server> = {}) {
  let now = first;
  const written = (key: string) => () => {
    now = next[key] ?? now;
    jess.writes.push([key, null]);
    return Response.json({ change_set_id: "c1", value: now });
  };
  const jess: Held = fakeSettings({ spaces: [space("p", "Personal")] }, fakeConnections(), {
    "GET /api/mcp/servers": () => Response.json(now ? [now] : []),
    "POST /api/mcp/configurations": (url, { body }) => {
      jess.writes.push([`configuration${url.search}`, body]);
      now = next.configuration ?? now;
      const refused = [{ name: "Files", why: "your_files" }];
      return Response.json({
        servers: now ? [now] : [],
        refused: next.configuration ? [] : refused,
      });
    },
    "POST /api/mcp/servers/*/version": written("version"),
    "POST /api/mcp/servers/*/version/accept": written("accept"),
    "POST /api/mcp/servers/*/try": written("try"),
    "POST /api/mcp/servers/*/keys/*/fields": (url) => {
      jess.writes.push([`field ${url.pathname.split("/")[6] ?? ""}`, null]);
      now = next.key ?? now;
      return Response.json({ path: "/api/secure-fields/once", seconds: 600 });
    },
    "PATCH /api/mcp/servers/*": (_, { body }) => {
      jess.writes.push(["change", body]);
      now = now && { ...now, ...(body as Partial<Server>) };
      return Response.json({ change_set_id: "c1", value: now });
    },
    "PUT /api/mcp/servers/*/hosts": (_, { body }) => {
      jess.writes.push(["hosts", body]);
      return Response.json({ change_set_id: "c1", value: now });
    },
  });
  return jess;
}

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("takes a pasted configuration to a working connection, a yes and a key at a time", async () => {
  const waits = { tools: [], problem: "not_signed_in" as const };
  const keys = [{ name: "LEDGER_KEY", secret_id: null }];
  const saved = [{ name: "LEDGER_KEY", secret_id: "k" }];
  const offered = { version: "1.0", digest: "seen" };
  const added = server({ version: null, keys }, { ...waits, problem: "not_accepted" });
  const jess = fakeService(null, {
    configuration: added,
    version: server({ version: null, keys, offered }, { ...waits, problem: "not_accepted" }),
    accept: server({ keys }, waits),
    key: server({ keys: saved }, waits),
    try: server({ keys: saved }),
  });
  renderAt("/settings/connections?open=configuration");

  const field = await screen.findByLabelText("Its configuration");
  fireEvent.change(field, { target: { value: PASTED } });
  await screen.findByRole("button", { name: "Personal" });
  fireEvent.click(screen.getByRole("button", { name: "Look it up" }));

  fireEvent.click(await screen.findByRole("button", { name: "Find its version" }));
  const yes = await screen.findByRole("button", { name: "Use ledger 1.0" });
  expect(screen.getByText("On your server, apart from everything else")).toBeInTheDocument();
  expect(screen.getByText("api.example.com")).toBeInTheDocument();
  fireEvent.click(yes);

  await waitFor(() => {
    expect(yes).not.toBeInTheDocument();
  });
  fireEvent.change(screen.getByLabelText("LEDGER_KEY"), { target: { value: KEY } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(await screen.findByRole("button", { name: "Connect it" }));

  expect(await screen.findByRole("switch", { name: "look" })).toBeChecked();
  expect(jess.writes.map(([what]) => what)).toEqual([
    "configuration?space_id=p",
    "version",
    "accept",
    "field LEDGER_KEY",
    "POST /api/secure-fields/once",
    "try",
  ]);
  expect(jess.writes[0]?.[1]).toEqual(JSON.parse(PASTED));
});

it("says why one of a configuration can't run here", async () => {
  fakeService(null);
  renderAt("/settings/connections?open=configuration");
  fireEvent.change(await screen.findByLabelText("Its configuration"), {
    target: { value: PASTED },
  });
  await screen.findByRole("button", { name: "Personal" });
  fireEvent.click(screen.getByRole("button", { name: "Look it up" }));

  const found = await screen.findByText("Files can't run here");
  expect(found.parentElement).toHaveTextContent(
    "It needs files, apps or a program of your computer",
  );
});

it("keeps the version in use until a yes, and changes what it reaches", async () => {
  const jess = fakeService(
    server({ offered: { version: "2.0", digest: "new" }, key_missed: true }),
    { accept: server({ version: "2.0" }) },
  );
  renderAt("/settings/connections?open=s");

  const pane = await screen.findByRole("region", { name: "Ledger" });
  expect(within(pane).getByText("ledger 1.0")).toBeInTheDocument();
  expect(within(pane).getByRole("alert")).toHaveTextContent("without its key");
  fireEvent.click(within(pane).getByRole("button", { name: "Change what it reaches" }));
  fireEvent.change(within(pane).getByLabelText("Reaches only"), {
    target: { value: "https://api.example.com/v1, files.example.com" },
  });
  fireEvent.click(within(pane).getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(jess.writes).toEqual([["hosts", { hosts: ["api.example.com", "files.example.com"] }]]);
  });
  fireEvent.click(await within(pane).findByRole("button", { name: "Use ledger 2.0" }));
  expect(await within(pane).findByText("ledger 2.0")).toBeInTheDocument();
});

it("keeps a copy of what I go through in it, until you say only a link", async () => {
  const jess = fakeService(server());
  renderAt("/settings/connections?open=s");
  const copy = await screen.findByRole("switch", { name: "Keep a copy" });
  expect(copy).toBeChecked();
  fireEvent.click(copy);
  await waitFor(() => {
    expect(copy).not.toBeChecked();
  });
  expect(jess.writes).toEqual([["change", { links_only: true }]]);
});
