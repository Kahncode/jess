// Connecting an app by asking for it: what is typed goes where it may, what was found is shown with what to look at, and
// nothing of yours goes to it before your yes.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeConnections } from "@/test/fake-connections";
import { found, foundView, type Server, service, tool } from "@/test/fake-services";
import { fakeEventSource } from "@/test/fakes";
import { type Held, fakeSettings, secret, space } from "@/test/fake-settings";

const KEY = "sk-typed-4f1d";
const leaveFor = vi.hoisted(() => vi.fn());
vi.mock("@/lib/leaving", async (original) => ({ ...(await original<object>()), leaveFor }));

/** Jess, which finds `view`, and has `added` once you said yes; its test leaves `tried`. */
function finding(view: Schemas["FoundView"], added?: Server, tried = added): Held {
  const now: { servers: Server[] } = { servers: [] };
  const record =
    (answer: () => unknown) =>
    (url: URL, { body }: { body: unknown }) => {
      jess.writes.push([`${url.pathname}${url.search}`, body]);
      return Response.json(answer());
    };
  const have = (server: Server | undefined) => () => {
    now.servers = server ? [server] : [];
    return { change_set_id: null, value: server };
  };
  const jess: Held = fakeSettings(
    {
      spaces: [space("p", "Personal"), space("w", "Work")],
      secrets: [secret("k", "Ledger key", false)],
    },
    fakeConnections(),
    {
      "GET /api/mcp/servers": () => Response.json(now.servers),
      "GET /api/mcp/found/*": () => Response.json(view),
      "POST /api/mcp/found": record(() => ({ ...view, state: "looking", found: null })),
      "POST /api/mcp/found/*/connect": record(have(added)),
      "POST /api/mcp/configurations": record(() => ({
        servers: [added],
        refused: [{ name: "Files", why: "your_files" }],
      })),
      "POST /api/mcp/servers/*/sign-in": record(() => ({
        address: "https://ledger.example/allow",
        seconds: 600,
      })),
      "POST /api/mcp/servers/*/fields/key": record(() => ({
        path: "/api/secure-fields/once",
        seconds: 600,
      })),
      "POST /api/mcp/servers/*/try": record(have(tried)),
    },
  );
  return jess;
}

const lookUp = async (text: string) => {
  fireEvent.change(await screen.findByLabelText("What do you want to connect?"), {
    target: { value: text },
  });
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Look it up" })).toBeEnabled();
  });
  fireEvent.click(screen.getByRole("button", { name: "Look it up" }));
};

beforeEach(() => {
  fakeEventSource();
  leaveFor.mockClear();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("looks up what you name, and signs in at its site only after your yes", async () => {
  const waiting = service({ way: "registration", problem: "not_signed_in", tools: [] });
  const jess = finding(foundView(), waiting);
  renderAt("/settings/connections?open=add");
  await lookUp("my Ledger");

  const pane = await screen.findByRole("region", { name: "Ledger" });
  expect(pane).toHaveTextContent("Not connected yet. This is what I found.");
  expect(pane).toHaveTextContent("Addressmcp.ledger.example/mcp");
  expect(pane).toHaveTextContent("Run byledger.example, the same site");
  expect(within(pane).getByRole("link", { name: "ledger.example/docs/mcp" })).toHaveAttribute(
    "href",
    "https://ledger.example/docs/mcp",
  );
  expect(jess.writes).toEqual([["/api/mcp/found", { asked: "my Ledger" }]]);

  fireEvent.click(await within(pane).findByRole("button", { name: "Work" }));
  fireEvent.click(within(pane).getByRole("button", { name: "Sign in at Ledger" }));
  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith("https://ledger.example/allow", null);
  });
  expect(jess.writes.slice(1)).toEqual([
    ["/api/mcp/found/f/connect", { space_id: "w", only_you_write: false, way: "registration" }],
    ["/api/mcp/servers/s/sign-in", undefined],
  ]);
});

it("saves a key only after your yes, then tests it and shows its tools", async () => {
  const jess = finding(
    foundView({ found: found({ ways: ["key"] }) }),
    service({ way: "key", problem: "not_signed_in", tools: [] }),
    service({ way: "open", tools: [tool("look"), tool("write", { acts: true, on: false })] }),
  );
  renderAt("/settings/connections?found=f");

  fireEvent.change(await screen.findByLabelText("Ledger key"), { target: { value: KEY } });
  await screen.findByRole("button", { name: "Personal" });
  fireEvent.click(screen.getByRole("button", { name: "Connect" }));

  expect(await screen.findByRole("switch", { name: "look" })).toBeChecked();
  expect(screen.getByRole("switch", { name: "write" })).not.toBeChecked();
  expect(screen.getByRole("heading", { name: "It works" })).toBeInTheDocument();
  expect(jess.writes.map(([what]) => what)).toEqual([
    "/api/mcp/found/f/connect",
    "/api/mcp/servers/s/fields/key",
    "POST /api/secure-fields/once",
    "/api/mcp/servers/s/try",
  ]);
  expect(JSON.stringify(jess.writes[0])).not.toContain(KEY);
});

it.each([
  ["other_domains", { other_domains: ["else.example"] }, /leads to else\.example/],
  [
    "new_domains",
    { new_domains: [{ domain: "ledger.example", registered_on: "2026-12-17" }] },
    /ledger\.example is very new/,
  ],
  ["unchecked_domains", { unchecked_domains: ["ledger.example"] }, /couldn't check how old/],
  ["gateway", { gateway: true }, /sees everything that goes through/],
])("warns of %s before the yes, which is then never the main button", async (_, more, says) => {
  finding(foundView({ found: found({ ways: ["registration"], ...more }) }));
  renderAt("/settings/connections?found=f");

  const pane = await screen.findByRole("region", { name: "Ledger" });
  expect(pane).toHaveTextContent("Check one thing first.");
  expect(pane).toHaveTextContent(says);
  expect(within(pane).getByRole("button", { name: "Connect anyway" })).not.toHaveClass("primary");
});

it("never sends a pasted configuration where a name goes", async () => {
  const pasted = `{"mcpServers": {"Ledger": {"url": "https://l.example", "headers": {"A": "${KEY}"}`;
  const jess = finding(foundView(), service({ problem: "not_signed_in" }));
  const { queryClient } = renderAt("/settings/connections?open=add");
  await lookUp(pasted);

  expect(await screen.findByText("I can't connect Files")).toBeInTheDocument();
  expect(jess.writes).toEqual([["/api/mcp/configurations?space_id=p", pasted]]);
  expect(document.documentElement.outerHTML).not.toContain(KEY);
  expect(
    JSON.stringify(
      queryClient
        .getQueryCache()
        .getAll()
        .map(({ state }) => state.data),
    ),
  ).not.toContain(KEY);
});

it("says why a sign-in that came back failed, on the page of its service", async () => {
  const waiting = service({ way: "registration", problem: "not_signed_in", tools: [] });
  const jess = fakeSettings({ spaces: [space("p", "Personal")] }, fakeConnections(), {
    "GET /api/mcp/servers": () => Response.json([waiting]),
  });
  renderAt("/settings/connections?sign_in=sign_in_cancelled&server=s");

  const pane = await screen.findByRole("region", { name: "Ledger" });
  expect(within(pane).getByRole("alert")).toHaveTextContent("You stopped the sign-in.");
  expect(within(pane).getByRole("button", { name: "Sign in at Ledger" })).toBeInTheDocument();
  expect(jess.writes).toEqual([]);
});
