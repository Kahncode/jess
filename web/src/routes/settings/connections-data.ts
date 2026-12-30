// What Connections reads, and the words of a secret's facts.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { MAPS_KEY } from "@/routes/connect/search";
import { BUCKET_SETUP } from "@/routes/settings/backups-data";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery } from "@/shell/live";

export type Secret = Schemas["SecretView"];

const REFRESH_MS = 60_000;

export const secretsQuery = {
  ...liveQuery({
    queryKey: ["secrets"],
    queryFn: async () => dataOf(await api.GET("/api/secrets")),
    // Each change of a secret has its entry in Activity, and nothing to undo: no table of its own is named
    tables: ["change_sets"],
  }),
  // A use outside a run moves "last used" with nothing in the live stream
  refetchInterval: REFRESH_MS,
};

const CONNECTIONS = "/settings/connections";

/** An account or a service open in Connections. */
export const accountAddress = (id: string) => `${CONNECTIONS}?open=${encodeURIComponent(id)}`;

/** The guide that brings the account's app and its two codes, as when Google refused the ones there are. */
export const clientGuide = (id: string) =>
  `${CONNECTIONS}?sign_in=client_refused&connection=${encodeURIComponent(id)}`;

const ownerOf = (secret: Secret, kind: string) => {
  const [provider, id] = secret.connection.split(":");
  return provider === kind ? id : undefined;
};

/** The account a secret belongs to, by its id; undefined for a key of none. */
export const accountOf = (secret: Secret) => ownerOf(secret, "google");

/** The MCP server a key belongs to, by its id. */
export const serviceOf = (secret: Secret) => ownerOf(secret, "mcp");

/** Whether the vault opens: when it doesn't, keys come back only once a new one is started on the server. */
export const vaultQuery = liveQuery({
  queryKey: ["vault"],
  queryFn: async () => dataOf(await api.GET("/api/vault")),
  // It changes outside Jess; a new vault then asks for its kit to be saved, and one that opens again says so
  tables: ["change_sets"],
});

/** The vault lost it, and its new value isn't tried yet: what needs it waits. */
export function isWaiting(secret: Secret): boolean {
  return secret.missing_since !== null && secret.back_at === null;
}

/** The address of the Google Maps key's setup. */
export const MAPS_SETUP = `/settings/connections?open=${MAPS_KEY}`;

/** Where a secret tested before it is saved gets its new value: its own setup. Undefined for any other. */
export function setupOf(secret: Secret): string | undefined {
  const service = serviceOf(secret);
  // A key in a variable is of one that runs on the server: its page tries it. Lost, that is where it comes back
  if (service && secret.scopes.length) return accountAddress(service);
  if (secret.kind === "bucket_key") return BUCKET_SETUP;
  return secret.kind === "maps_key" ? MAPS_SETUP : undefined;
}

/** Why a change of a secret was refused. */
export const REFUSED = {
  not_found: "It was deleted already.",
  invalid_value: "I can't save that: it is empty, too long or not text.",
  secrets_unavailable: "My vault doesn't answer, so nothing changed. Try again.",
  vault_cannot_open: "I can't open my vault, so nothing changed.",
  updating: "I'm updating, back shortly. Nothing changed.",
};

/** Where it may be sent: its hosts, and for a bucket's key that the bucket is yours. */
function goesTo(secret: Secret): string {
  const hosts = secret.allowed_hosts.join(", ");
  if (!hosts) return "Nowhere";
  return secret.kind === "bucket_key" ? `your bucket at ${hosts}` : hosts;
}

export function factsOf(format: Formatter, secret: Secret): [term: string, value: string][] {
  const facts: [string, string][] = [
    ["Saved", format.date(secret.saved_at)],
    ["Last used", secret.last_used_at ? inSentence(format.ago(secret.last_used_at)) : "Not yet"],
    ["Goes only to", goesTo(secret)],
  ];
  if (secret.expires_at) facts.push(["Stops working", inSentence(format.when(secret.expires_at))]);
  return facts;
}

// The card before a secret stops working, and its answer that opens it here (jess/commands/secrets/expiring.py)
const EXPIRING = "secrets.expiring";
const RENEW = "renew";

/** The address "Replace it" on a card about a secret opens, ready for the new value; null for any other answer. */
export function opensSecret(
  card: { kind: string; matter_key: string },
  answer: { template: string; option?: string },
): string | null {
  if (card.kind !== EXPIRING || answer.option !== RENEW) return null;
  const id = card.matter_key.slice(`${EXPIRING}:`.length);
  return `/settings/connections?open=${encodeURIComponent(id)}&replace=true`;
}
