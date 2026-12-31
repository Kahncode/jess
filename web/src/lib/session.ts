// Whether this device is signed in: `GET /api/session` answers 401 once it isn't. Only a 401 counts as signed out: when
// the server can't be reached, the app opens as it is, and the API still refuses what needs a session.

import type { QueryClient } from "@tanstack/react-query";

import type { Schemas } from "@/api/client";
import { clearOffline } from "@/lib/offline";
import { stopReading } from "@/lib/reading";
import { forgetTheme } from "@/lib/theme";
import { keepLine } from "@/lib/undo-line-kept";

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
 * Whether no setup code has made this Jess's user yet: signing in is then the onboarding's first step. When the server
 * can't say, it isn't: the sign-in page also takes the code.
 */
export async function fetchFresh(): Promise<boolean> {
  try {
    const response = await fetch("/api/setup", { headers: { Accept: "application/json" } });
    if (!response.ok) return false;
    return ((await response.json()) as Schemas["SetupState"]).fresh;
  } catch {
    return false;
  }
}

/**
 * The session ended: the app says so, and forgets what it kept for offline, so no card, queued answer or theme is left
 * on the device (tech §1.16).
 */
export async function sessionEnded(queryClient: QueryClient): Promise<void> {
  queryClient.setQueryData(SESSION_QUERY_KEY, false);
  keepLine(null);
  stopReading();
  queryClient.removeQueries({ queryKey: ["inbox"] });
  queryClient.removeQueries({ queryKey: ["day"] });
  queryClient.removeQueries({ queryKey: ["routine-run"] });
  await Promise.all([clearOffline(), forgetTheme()]).catch(() => undefined);
}
