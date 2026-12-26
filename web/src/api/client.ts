// The typed client of Jess's API, from the types scripts/api_client.py generates from its OpenAPI document. Reads are
// `api.GET(...)`; a write goes through `send`, which adds the CSRF header and an idempotency key kept across retries.

import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import { withKey, type WriteHeaders } from "@/lib/api";

export type Schemas = components["schemas"];

export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  // Looked up at each call, not once: tests stub it
  fetch: (request: Request) => globalThis.fetch(request),
});

/** A refused answer: its status and `error` code, such as `changed_since`. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string | null,
    readonly body: unknown,
  ) {
    super(`The API answered ${String(status)}${code ? ` ${code}` : ""}`);
  }
}

function codeOf(body: unknown): string | null {
  const code = (body as { error?: unknown } | null | undefined)?.error;
  return typeof code === "string" ? code : null;
}

/** The data of an answer, or its ApiError. */
export function dataOf<T>(answer: { data?: T; error?: unknown; response: Response }): T {
  if (answer.data === undefined || !answer.response.ok) {
    throw new ApiError(answer.response.status, codeOf(answer.error), answer.error);
  }
  return answer.data;
}

/** Send a write with its headers, and give its data, or throw its ApiError. */
export async function send<T>(
  call: (init: {
    headers: WriteHeaders;
  }) => Promise<{ data?: T; error?: unknown; response: Response }>,
  key?: string,
): Promise<T> {
  return dataOf(await withKey((headers) => call({ headers }), key));
}
