// Connecting a Google account to Jess: its app, its sign-in at the fake Google, and the way back. Through Jess's API but
// for Google's page: the screens that connect an account have their own journey (google.spec.ts).

import type { Page } from "@playwright/test";

import { ACCOUNT, APP } from "./google";
import { expect, write } from "./journey";
import { GOOGLE } from "./stack";

/** Connect an account of the fake Google. Returns the address of its connection in the API. */
export async function connect(jess: Page, account = ACCOUNT): Promise<string> {
  const spaces = await jess.evaluate(async () => {
    return (await (await fetch("/api/spaces")).json()) as { id: string }[];
  });
  const body = { provider: "google", kind: "personal", space_id: spaces[0]?.id };
  const added = await write<{ value: { id: string } }>(jess, "POST", "/api/connections", body);
  const connection = `/api/connections/${added.value.id}`;
  const field = await write<{ path: string }>(jess, "POST", `${connection}/client/fields`);
  await jess.evaluate(
    async ([path, app]) => {
      const headers = { "Content-Type": "application/octet-stream", "X-Jess-CSRF": "1" };
      await fetch(path, { method: "POST", headers, body: app });
    },
    [field.path, JSON.stringify(APP)] as const,
  );
  const signIn = await write<{ address: string }>(jess, "POST", `${connection}/sign-in`);
  expect(signIn.address.startsWith(GOOGLE)).toBe(true);

  await jess.goto(signIn.address);
  await jess.locator(`button[value="${account}"]`).click();
  await expect(jess).toHaveURL(`/settings/connections?connected=${added.value.id}`);
  return connection;
}
