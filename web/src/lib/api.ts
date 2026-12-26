// Calls to Jess's API (docs/guides/backend.md, The API's guard). A write carries the CSRF header and an idempotency
// key, the same on each try: when the network fails, it is sent again, and the server answers a repeat with the first
// answer, so it never applies twice. The browser adds its Origin, which the API checks against Jess's address.

import { noteAnswer } from "@/lib/updating";

export const CSRF_HEADER = "X-Jess-CSRF";
export const IDEMPOTENCY_HEADER = "Idempotency-Key";
// Before each new try, after the network failed
export const RETRY_DELAYS_MS = [1000, 4000];

export type WriteHeaders = Record<string, string>;

const pause = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });

/**
 * Send a write: `send` gets the headers it carries, and runs again with the same ones while the network fails. Rejects
 * only when the server still can't be reached. `key`: one kept from before, when it may have been sent already.
 */
export async function withKey<T extends { response: Response; error?: unknown } | Response>(
  send: (headers: WriteHeaders) => Promise<T>,
  key: string = crypto.randomUUID(),
): Promise<T> {
  const headers = { [CSRF_HEADER]: "1", [IDEMPOTENCY_HEADER]: key };
  for (let tried = 0; ; tried++) {
    try {
      const answer = await send(headers);
      // The typed client has read the body already: it gives the refusal it found in it
      if (answer instanceof Response) noteAnswer(answer);
      else noteAnswer(answer.response, answer.error);
      return answer;
    } catch (error) {
      // fetch rejects with a TypeError when the request never got an answer
      const delay = RETRY_DELAYS_MS[tried];
      if (!(error instanceof TypeError) || delay === undefined) throw error;
      await pause(delay);
    }
  }
}

/** A write under /api: JSON in and out. Rejects only when the server can't be reached. */
export function write(path: string, body?: unknown, method = "POST"): Promise<Response> {
  return withKey((headers) =>
    fetch(path, {
      method,
      credentials: "same-origin",
      headers: { Accept: "application/json", "Content-Type": "application/json", ...headers },
      body: JSON.stringify(body ?? {}),
    }),
  );
}

/** The `error` code of a refused answer, such as `setup_code_locked`, or null. */
export async function errorCode(response: Response): Promise<string | null> {
  try {
    const body = (await response.clone().json()) as { error?: unknown } | null;
    return typeof body?.error === "string" ? body.error : null;
  } catch {
    return null;
  }
}
