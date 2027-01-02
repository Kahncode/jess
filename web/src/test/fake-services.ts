// Stand-ins for the services you connected, and for what was found of one you asked for.

import type { Schemas } from "@/api/client";

export type Server = Schemas["ServerView"];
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

export function tool(name: string, more: Partial<Schemas["ToolView"]> = {}): Schemas["ToolView"] {
  const as = {
    title: "",
    description: "",
    acts: false,
    deletes: false,
    searches: false,
    on: true,
    differences: [],
  };
  return { id: name, name, state: "accepted", offered: null, ...as, ...more };
}

/** One on the web, that lets anyone in and works. */
export function service(more: Partial<Server> = {}): Server {
  return {
    id: "s",
    space_id: "p",
    name: "Ledger",
    address: "https://mcp.ledger.example/mcp",
    local: null,
    api: null,
    transport: "http",
    way: "open",
    key_header: "Authorization",
    key_prefix: "Bearer ",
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

/** One that runs on Jess's own server. */
export const localService = (local: Partial<Local> = {}, more: Partial<Server> = {}): Server =>
  service({
    address: null,
    transport: null,
    way: "local",
    key_prefix: "",
    local: { ...LOCAL, ...local },
    ...more,
  });

export function found(more: Partial<Schemas["Found"]> = {}): Schemas["Found"] {
  return {
    kind: "server",
    name: "Ledger",
    why: "",
    page: "https://ledger.example/docs/mcp",
    address: "https://mcp.ledger.example/mcp",
    package: null,
    ways: ["registration"],
    run_by: "ledger.example",
    other_domains: [],
    new_domains: [],
    unchecked_domains: [],
    gateway: false,
    ...more,
  };
}

export function foundView(more: Partial<Schemas["FoundView"]> = {}): Schemas["FoundView"] {
  return {
    id: "f",
    asked: "my Ledger",
    state: "found",
    why: null,
    found: found(),
    space_id: null,
    chat_id: null,
    server_id: null,
    card: null,
    created_at: "2026-12-20T08:00:00Z",
    ...more,
  };
}
