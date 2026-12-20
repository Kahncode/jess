// Whether this device is signed in: `GET /api/session` answers 401 once it isn't. Only a 401 counts as signed out: when
// the server can't be reached, the app opens as it is, and the API still refuses what needs a session.

import type { QueryClient } from "@tanstack/react-query";

import { clearOffline } from "@/lib/offline";
import { forgetTheme } from "@/lib/theme";

export const SESSION_QUERY_KEY = ["session"] as const;

export async function fetchSignedIn(): Promise<boolean> {
  try {
    const response = await fetch("/api/session", { headers: { Accept: "application/json" } });
    return response.status !== 401;
  } catch {
    return true;
  }
}

/**
 * The session ended: the app says so, and forgets what it kept for offline, so no card, queued answer or theme is left
 * on the device (tech §1.16).
 */
export async function sessionEnded(queryClient: QueryClient): Promise<void> {
  queryClient.setQueryData(SESSION_QUERY_KEY, false);
  queryClient.removeQueries({ queryKey: ["inbox"] });
  await Promise.all([clearOffline(), forgetTheme()]).catch(() => undefined);
}
