// The MCP servers that run on Jess's own server (tech §5.2), as Connections shows them: what it reads, and its words.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Status } from "@/components/surfaces";
import { REFUSED } from "@/routes/settings/connections-data";
import { liveQuery } from "@/shell/live";

export type Service = Schemas["ServerView"] & { local: Schemas["LocalView"] };
export type Tool = Schemas["ToolView"];

/** The address of what takes a configuration. */
export const CONFIGURATION = "configuration";

const isLocal = (server: Schemas["ServerView"]): server is Service => server.local !== null;

export const servicesQuery = liveQuery({
  queryKey: ["services"],
  queryFn: async () => dataOf(await api.GET("/api/mcp/servers")).filter(isLocal),
  tables: ["mcp_servers", "mcp_packages", "mcp_tools", "secrets"],
});

/** Why one of a configuration can't run here. */
export const CANNOT_RUN: Record<Schemas["CannotRun"], string> = {
  on_the_web: "It is on the web, so there is nothing to run. Its address connects it, not this.",
  your_files: "It needs files, apps or a program of your computer, which I can't reach.",
  docker: "It needs Docker, which I never give to what I run.",
  unknown_command: "I don't know how it starts. I run packages of Python and Node, by uvx or npx.",
  key_in_command:
    "Its key is in its command or inside a longer setting, where I can't keep it from the program.",
  too_many: "It has more options than I take.",
};

export const REFUSALS = {
  ...REFUSED,
  not_a_configuration:
    "I can't read that. Paste the whole configuration, as the other assistant has it.",
  host_refused: "One of these isn't the name of a site on the web.",
  too_many_hosts: "It reaches 20 sites already, the most there may be.",
  version_changed: "I found another version since. Look at it again.",
  package_too_new:
    "It was published less than a week ago. I wait a week, in case someone finds it does harm.",
  package_vulnerable: "It, or something it needs, has a known security hole, so I don't run it.",
  package_refused:
    "I can't get this package as the configuration asks for it. I also leave out what is under a week old.",
  bad_requirement: "I can't get this package as the configuration asks for it.",
  bad_lock: "The package index doesn't say enough about it for me to trust it.",
  not_accepted: "Say yes to its version first.",
  server_stopped:
    "Its program stopped before it answered. It may need something it can't have here.",
  server_silent: "Its program didn't answer in time, so I stopped it.",
  server_busy: "Something else I do is using it, one at a time. Try again in a minute.",
  server_failed: "Its program answered in a way I can't use.",
  no_sandbox: "I can't run programs now. Try again later.",
};

const WHY: Record<Schemas["ServerProblem"], string> = {
  not_accepted: "Not connected yet",
  not_signed_in: "Not connected yet",
  sign_in_ended: "Needs a new sign-in",
  client_refused: "Refused",
  key_refused: "Its key is refused",
};

/** Its health, in a word or two, with its dot. */
export function serviceHealth({ health, problem, tools }: Service): {
  status: Status;
  text: string;
} {
  if (problem) return { status: "failed", text: WHY[problem] };
  if (!tools.length) return { status: "soon", text: "Not connected yet" };
  if (tools.some(({ offered }) => offered)) return { status: "soon", text: "Changed" };
  return health === "expiring"
    ? { status: "soon", text: "Its key ends soon" }
    : { status: "done", text: "Working" };
}

/** What it still needs before it can be used, the first first; null: nothing. */
export function nextStep({
  local,
  tools,
  problem,
}: Service): "find" | "accept" | "key" | "try" | null {
  if (!local.version) return local.offered ? "accept" : "find";
  if (local.keys.some(({ secret_id }) => !secret_id)) return "key";
  return problem || !tools.length ? "try" : null;
}

/** The hosts typed, however they are apart. */
export const hostsIn = (text: string): string[] =>
  text
    .split(/[\s,]+/)
    .map((host) => host.replace(/^https?:\/\//, "").replace(/\/.*$/, ""))
    .filter(Boolean);
