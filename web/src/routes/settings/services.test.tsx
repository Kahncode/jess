import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeConnections } from "@/test/fake-connections";
import { type Server, localService as hereOn } from "@/test/fake-services";
import { fakeEventSource } from "@/test/fakes";
import { type Held, fakeSettings, space } from "@/test/fake-settings";

const KEY = "sk-typed-4f1d";
const PASTED = JSON.stringify({ mcpServers: { Ledger: { command: "uvx", args: ["ledger"] } } });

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
  const added = hereOn({ version: null, keys }, { ...waits, problem: "not_accepted" });
  const jess = fakeService(null, {
    configuration: added,
    version: hereOn({ version: null, keys, offered }, { ...waits, problem: "not_accepted" }),
    accept: hereOn({ keys }, waits),
    key: hereOn({ keys: saved }, waits),
    try: hereOn({ keys: saved }),
  });
  renderAt("/settings/connections?open=add");

  const field = await screen.findByLabelText("What do you want to connect?");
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

it("says why one of a configuration can't be connected", async () => {
  fakeService(null);
  renderAt("/settings/connections?open=add");
  fireEvent.change(await screen.findByLabelText("What do you want to connect?"), {
    target: { value: PASTED },
  });
  await screen.findByRole("button", { name: "Personal" });
  fireEvent.click(screen.getByRole("button", { name: "Look it up" }));

  const found = await screen.findByText("I can't connect Files");
  expect(found.parentElement).toHaveTextContent(
    "It needs files, apps or a program of your computer",
  );
});

it("keeps the version in use until a yes, and changes what it reaches", async () => {
  const jess = fakeService(
    hereOn({ offered: { version: "2.0", digest: "new" }, key_missed: true }),
    { accept: hereOn({ version: "2.0" }) },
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
  const jess = fakeService(hereOn());
  renderAt("/settings/connections?open=s");
  const copy = await screen.findByRole("switch", { name: "Keep a copy" });
  expect(copy).toBeChecked();
  fireEvent.click(copy);
  await waitFor(() => {
    expect(copy).not.toBeChecked();
  });
  expect(jess.writes).toEqual([["change", { links_only: true }]]);
});
