// Calls to Jess's API (docs/guides/backend.md, The API's guard). A write carries the CSRF header and a new idempotency
// key; the browser adds its Origin, which the API checks against Jess's address.

export const CSRF_HEADER = "X-Jess-CSRF";

/** A write under /api: JSON in and out. Rejects only when the server can't be reached. */
export function write(path: string, body?: unknown, method = "POST"): Promise<Response> {
  return fetch(path, {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      [CSRF_HEADER]: "1",
      "Idempotency-Key": crypto.randomUUID(),
    },
    body: JSON.stringify(body ?? {}),
  });
}

/** The `error` code of a refused answer, such as `setup_code_locked`, or null. */
export async function errorCode(response: Response): Promise<string | null> {
  try {
    const body = (await response.json()) as { error?: unknown } | null;
    return typeof body?.error === "string" ? body.error : null;
  } catch {
    return null;
  }
}
