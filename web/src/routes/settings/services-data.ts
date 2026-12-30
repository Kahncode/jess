// The services you connected (tech §5.2, §5.8): an MCP server on the web, one that runs on Jess's own server, or an API,
// as Connections shows them: what it reads, what each still needs, and its words.

import { queryOptions } from "@tanstack/react-query";

import { api, ApiError, dataOf, type Schemas } from "@/api/client";
import type { Status } from "@/components/surfaces";
import { REFUSED } from "@/routes/settings/connections-data";
import { refusalText } from "@/routes/settings/data";
import { liveQuery } from "@/shell/live";

export type Service = Schemas["ServerView"];
/** One that runs on Jess's own server. */
export type LocalService = Service & { local: Schemas["LocalView"] };
/** One that is called by its description. */
export type ApiService = Service & { api: Schemas["ApiView"] };
export type Tool = Schemas["ToolView"];

export const isLocal = (service: Service): service is LocalService => service.local !== null;
export const isApi = (service: Service): service is ApiService => service.api !== null;

const READING_MS = 3000;
const isReading = ({ api: described }: Service) => described?.state === "reading";

export const servicesQuery = queryOptions({
  ...liveQuery({
    queryKey: ["services"],
    queryFn: async () => dataOf(await api.GET("/api/mcp/servers")),
    tables: ["mcp_servers", "mcp_packages", "mcp_apis", "mcp_tools", "secrets"],
  }),
  // What reads an API's description is a run, whose end alone writes in none of these
  refetchInterval: ({ state }) => (state.data?.some(isReading) ? READING_MS : false),
});

/** Why one of a configuration can't be connected. */
export const CANNOT_RUN: Record<Schemas["CannotRun"], string> = {
  on_the_web:
    "Its address isn't one of the public web that starts with https, so I can't reach it.",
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
  server_failed: "It answered in a way I can't use.",
  no_answer: "It doesn't answer. Try again in a few minutes.",
  address_not_allowed: "I can only reach an address of the public web that starts with https.",
  api_changed: "I read it again since. Look at it once more.",
  api_accepted: "You said yes to it already.",
  tool_changed: "It changed again since. Look at it once more.",
  tool_acts: "This one changes things, so it can't search.",
  nothing_found: "It is connected already, or there is nothing to connect.",
  no_sandbox: "I can't run programs now. Try again later.",
};

/** Why a server, or its sign-in, refused. */
const SERVER_SAYS: Partial<Record<string, string>> = {
  not_a_server: "What answers there isn't something I can connect to.",
  no_sign_in: "It asks for a sign-in, and doesn't say where in a way I trust.",
  registration_refused: "It doesn't let me sign in by myself. It needs an app of yours there.",
  client_refused: "It doesn't accept these two codes. Copy both again from your app there.",
  state_refused: "That sign-in took too long, or was used already. Sign in again.",
  sign_in_cancelled: "You stopped the sign-in. Sign in whenever you want.",
  sign_in_refused: "It didn't finish the sign-in. Sign in again.",
  sign_in_ended: "It ended the sign-in. Sign in again.",
  key_refused: "It refused this key. Copy it again, whole.",
  no_address: "I don't know my own address, so it has nowhere to send you back to.",
  not_signed_in: "It needs a sign-in or a key first.",
};

/** What a sign-in that came back refused means. */
export const signInRefusal = (refusal: string) =>
  SERVER_SAYS[refusal] ?? "The sign-in didn't work. Try again.";

/** Why a write about a service was refused. */
export function serviceRefusal(error: unknown): string {
  const refusal =
    error instanceof ApiError && (error.body as { refusal?: unknown } | null)?.refusal;
  const said = typeof refusal === "string" ? SERVER_SAYS[refusal] : undefined;
  return said ?? refusalText(error, REFUSALS);
}

const WHY: Record<Schemas["ServerProblem"], string> = {
  not_accepted: "Not connected yet",
  not_signed_in: "Not connected yet",
  sign_in_ended: "Needs a new sign-in",
  client_refused: "Its codes are refused",
  key_refused: "Its key is refused",
};

/** Its health, in a word or two, with its dot. */
export function serviceHealth({ api: described, health, problem, tools }: Service): {
  status: Status;
  text: string;
} {
  if (described?.state === "reading") return { status: "active", text: "Reading what it can do" };
  if (described?.state === "failed") return { status: "failed", text: "I couldn't read it" };
  if (problem) return { status: "failed", text: WHY[problem] };
  if (!tools.length) return { status: "soon", text: "Not connected yet" };
  if (tools.some(({ offered }) => offered)) return { status: "soon", text: "Changed" };
  return health === "expiring"
    ? { status: "soon", text: "Its key ends soon" }
    : { status: "done", text: "Working" };
}

const holds = ({ secrets }: Service, kind: Schemas["SecretView"]["kind"]) =>
  secrets.find((each) => each.kind === kind && each.missing_since === null);

export interface ServiceKey {
  label: string;
  /** Of one that runs here: the variable it goes in. null: the key of its address. */
  variable: string | null;
  /** The one saved; null: it waits for one. */
  secretId: string | null;
}

/** Its keys, each saved or waited for. One it refused is waited for again. */
export function keysOf(service: Service): ServiceKey[] {
  if (service.local)
    return service.local.keys.map(({ name, secret_id }) => ({
      label: name,
      variable: name,
      secretId: secret_id,
    }));
  // An API's is known once you said yes to where it goes
  if (service.way !== "key" || service.problem === "not_accepted") return [];
  const saved = service.problem === "key_refused" ? undefined : holds(service, "api_key");
  return [{ label: `${service.name} key`, variable: null, secretId: saved?.id ?? null }];
}

export type Step = "find" | "accept" | "read" | "reading" | "key" | "codes" | "sign-in" | "try";

function signInStep(service: Service): Step | null {
  const { problem, way } = service;
  if (problem === null) return null;
  const codes = problem !== "client_refused" && holds(service, "oauth_client");
  return way === "app" && !codes ? "codes" : "sign-in";
}

/** What it still needs before it can be used, the first first; null: nothing. */
export function nextStep(service: Service): Step | null {
  const { api: described, local, problem, tools, way } = service;
  if (local && !local.version) return local.offered ? "accept" : "find";
  if (described && described.state !== "accepted")
    return ({ reading: "reading", failed: "read", offered: "accept" } as const)[described.state];
  if (way === "registration" || way === "app") {
    const step = signInStep(service);
    if (step) return step;
  }
  if (keysOf(service).some(({ secretId }) => !secretId)) return "key";
  return problem || !tools.length ? "try" : null;
}

/** The hosts typed, however they are apart. */
export const hostsIn = (text: string): string[] =>
  text
    .split(/[\s,]+/)
    .map((host) => host.replace(/^https?:\/\//, "").replace(/\/.*$/, ""))
    .filter(Boolean);
