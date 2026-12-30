// What Connections reads of your other agents, and its words (features §18b): their keys, never with a secret.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { typedAmount } from "@/routes/costs/data";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery } from "@/shell/live";

export type AgentKey = Schemas["AgentKeyView"];
export type AgentPage = Schemas["AgentKeyPage"];
export type ShownKey = Schemas["ShownKey"];

/** The page that lets another in, as `open` names it in the address. */
export const NEW_AGENT = "new-agent";

const REFRESH_MS = 60_000;

export const AGENTS_KEY = ["agents"] as const;

export const agentsQuery = {
  ...liveQuery({
    queryKey: AGENTS_KEY,
    queryFn: async () => dataOf(await api.GET("/api/agents")),
    tables: ["change_sets"],
  }),
  // A use of the key moves "last here" with nothing in the live stream
  refetchInterval: REFRESH_MS,
};

export const agentQuery = (id: string) => ({
  ...liveQuery({
    queryKey: [...AGENTS_KEY, id],
    queryFn: async () =>
      dataOf(await api.GET("/api/agents/{key_id}", { params: { path: { key_id: id } } })),
    tables: ["change_sets"],
  }),
  refetchInterval: REFRESH_MS,
});

/** Why a key wasn't made, changed or replaced. */
export const REFUSED: Readonly<Record<string, string>> = {
  ends_before_today: "That day is over already. Pick a later one.",
  talk_needs_read: "Turn on Read first: my answers say what it could read.",
  shown_once:
    "The key was made, but it got lost on its way here. Open the agent in the list, and press New key.",
};

/** What is typed as the most a month: null for none, undefined when it isn't an amount. */
export function mostOf(typed: string): number | null | undefined {
  const text = typed.trim();
  return text ? (typedAmount(text) ?? undefined) : null;
}

/** At its row's end: when it was last here. */
export function lastHere(key: AgentKey, format: Formatter): string {
  if (key.ended) return "Ended";
  return key.last_used_at ? format.ago(key.last_used_at) : "Not used yet";
}

/** "Work", "Work and Personal", "Work, Personal and Family". */
function listed(names: readonly string[]): string {
  const last = names.at(-1) ?? "";
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${last}` : last;
}

/** Under its name: "For Work. Last here 12 min ago." */
export function aboutKey(
  key: AgentKey,
  spaces: readonly Pick<Schemas["SpaceListed"], "id" | "name">[],
  format: Formatter,
): string {
  const names = spaces.filter(({ id }) => key.space_ids.includes(id)).map(({ name }) => name);
  const ago = key.last_used_at && format.ago(key.last_used_at);
  return [
    names.length > 0 && `For ${listed(names)}.`,
    key.ended && "Its key has ended.",
    ago ? `Last here ${inSentence(ago)}.` : "Not used yet.",
  ]
    .filter(Boolean)
    .join(" ");
}

/** What goes in the agent's MCP servers, with its key. */
export function configOf({ mcp_address, secret }: ShownKey): string {
  const jess = { type: "http", url: mcp_address, headers: { Authorization: `Bearer ${secret}` } };
  return JSON.stringify({ mcpServers: { jess } }, null, 2);
}
