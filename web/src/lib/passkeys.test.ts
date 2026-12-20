import { expect, it } from "vitest";

import { fromBase64url, toBase64url } from "@/lib/passkeys";

it("reads and writes base64url as the server does: - and _, without padding", () => {
  const bytes = new Uint8Array([251, 255, 191, 0, 1]);
  expect(toBase64url(bytes.buffer)).toBe("-_-_AAE");
  expect(new Uint8Array(fromBase64url("-_-_AAE"))).toEqual(bytes);
});
