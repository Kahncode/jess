// Leaving for another site's sign-in, and coming back. A provider always sends the browser back to Settings, Connections
// (jess/api/oauth.py); a sign-in started from another page, such as the onboarding, goes on there, in the same tab.

import { returnTo } from "@/lib/return-to";

const KEY = "jess-sign-in-from";

/** Open another site in this tab. `from`: the page to come back to, Settings when null. */
export function leaveFor(address: string, from: string | null): void {
  if (from === null) sessionStorage.removeItem(KEY);
  else sessionStorage.setItem(KEY, from);
  location.assign(address);
}

/** The sign-in never came back, and you went on without it: nothing returns to where it was started. */
export function forgetReturn(): void {
  sessionStorage.removeItem(KEY);
}

/** Where the sign-in that just came back was started, with what came back in its address. Once: null from then on. */
export function takeReturn(brought: Readonly<Record<string, string>>): string | null {
  const from = sessionStorage.getItem(KEY);
  if (from === null) return null;
  sessionStorage.removeItem(KEY);
  const url = new URL(returnTo(from), location.origin);
  for (const [name, value] of Object.entries(brought)) url.searchParams.set(name, value);
  return url.pathname + url.search;
}
