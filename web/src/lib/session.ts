// Whether this device is signed in: `GET /api/session` answers 401 once it isn't. Only a 401 counts as signed out: when
// the server can't be reached, the app opens as it is, and the API still refuses what needs a session.

export const SESSION_QUERY_KEY = ["session"] as const;

export async function fetchSignedIn(): Promise<boolean> {
  try {
    const response = await fetch("/api/session", { headers: { Accept: "application/json" } });
    return response.status !== 401;
  } catch {
    return true;
  }
}
