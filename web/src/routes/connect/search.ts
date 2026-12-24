// Where connecting an account stands, in the page's address: the same words in Settings and in the onboarding, and those
// a provider's redirect brings (jess/api/oauth.py). A reload, or Back, shows the same thing.

export interface ConnectSearch {
  /** `google`: a new account; `maps-key`: the Google Maps key's setup. Or the id of the connection open. */
  open?: string;
  /** The connection that just signed in. */
  connected?: string;
  /** Why a sign-in failed, and the connection it was for, when it is known. */
  sign_in?: string;
  connection?: string;
}

const NAMES = ["open", "connected", "sign_in", "connection"] as const;

export const NEW_GOOGLE = "google";
export const MAPS_KEY = "maps-key";

/** What an address says of it. */
export function connectSearch(search: Record<string, unknown>): ConnectSearch {
  return Object.fromEntries(
    NAMES.flatMap((name) => {
      const value = search[name];
      return typeof value === "string" ? [[name, value]] : [];
    }),
  );
}

/**
 * What a provider's redirect brought, if this address is one. An account `reconnected` has its own page in Settings
 * alone: elsewhere it is one that just signed in.
 */
export function broughtBack({
  connected,
  reconnected,
  sign_in,
  connection,
}: ConnectSearch & { reconnected?: string }) {
  if (reconnected !== undefined) return { connected: reconnected };
  if (connected !== undefined) return { connected };
  if (sign_in !== undefined) return { sign_in, ...(connection !== undefined && { connection }) };
  return null;
}
