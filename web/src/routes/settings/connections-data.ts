// What Connections reads, and the words of a secret's facts.

import { api, dataOf, type Schemas } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { inSentence } from "@/routes/settings/device-names";
import { liveQuery } from "@/shell/live";

export type Secret = Schemas["SecretView"];

export const secretsQuery = liveQuery({
  queryKey: ["secrets"],
  queryFn: async () => dataOf(await api.GET("/api/secrets")),
  // Each change and use of a secret has its entry in Activity, and nothing to undo: no table of its own is named
  tables: ["change_sets"],
});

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
