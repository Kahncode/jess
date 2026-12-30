// Which cards of the Inbox are about a service, and where each opens (service-card.tsx).

import type { Card } from "@/routes/inbox/data";
import { besideOf } from "@/routes/inbox/time-words";
import { accountAddress } from "@/routes/settings/connections-data";
import { foundAddress } from "@/routes/settings/found-data";

/** Where a card about a service opens; null for any other card. */
export function serviceAddress(card: Card): string | null {
  const found = besideOf(card, "found_connection");
  if (found) return foundAddress(found.found_id);
  const server = besideOf(card, "server");
  return server ? accountAddress(server.server_id) : null;
}
