// Saving a value through a secure field (docs/guides/frontend.md, Secrets): the API opens a one-time path, and the value
// is posted there as it is. It is in no JSON, no query cache and no answer, and never sent twice.

import { type Schemas, ApiError, dataOf, send } from "@/api/client";
import { CSRF_HEADER } from "@/lib/api";
import { noteAnswer } from "@/lib/updating";

type Open = Parameters<typeof send<Schemas["SecureField"]>>[0];

async function post(open: Open, value: string): Promise<{ body: unknown; response: Response }> {
  const field = await send(open);
  const response = await fetch(field.path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/octet-stream",
      [CSRF_HEADER]: "1",
    },
    body: new TextEncoder().encode(value),
  });
  const body: unknown = await response.json().catch(() => null);
  noteAnswer(response, body);
  if (!response.ok) {
    const code = (body as { error?: string } | null)?.error ?? null;
    throw new ApiError(response.status, code, body);
  }
  return { body, response };
}

/** Open a field and save the value in it. Throws an ApiError when refused; what was saved otherwise, never the value. */
export async function saveValue(open: Open, value: string): Promise<Schemas["SecretView"]> {
  const { body, response } = await post(open, value);
  return dataOf({ data: body as Schemas["SecretView"], response });
}

/** As `saveValue`, for a value that is handed over and kept nowhere, so nothing was saved to tell of. */
export async function handOver(open: Open, value: string): Promise<void> {
  await post(open, value);
}
