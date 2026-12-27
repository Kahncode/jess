// Connecting a Google account to Jess: its app, its sign-in at the fake Google, and the way back. Through Jess's API but
// for Google's page: the screens that connect an account have their own journey (google.spec.ts).

import type { Page } from "@playwright/test";

import { ACCOUNT, APP } from "./google";
import { expect, write } from "./journey";
import { GOOGLE } from "./stack";

interface Setup {
  state: string;
  calendar_id: string;
}

/** Give a secret as a secure field does: opened at `path`, then the value alone. */
export async function saveSecret(jess: Page, path: string, value: string): Promise<void> {
  const field = await write<{ path: string }>(jess, "POST", path);
  const saved = await jess.evaluate(
    async ([path, value]) => {
      const headers = { "Content-Type": "application/octet-stream", "X-Jess-CSRF": "1" };
      return (await fetch(path, { method: "POST", headers, body: value })).ok;
    },
    [field.path, value] as const,
  );
  expect(saved).toBe(true);
}

/** What Jess may do in the account's mailbox, as chosen before the sign-in. */
interface MailChoice {
  on: boolean;
  send?: boolean;
  organize?: boolean;
}

/** Connect an account of the fake Google. Returns the address of its connection in the API. */
export async function connect(jess: Page, account = ACCOUNT, mail?: MailChoice): Promise<string> {
  const spaces = await jess.evaluate(async () => {
    return (await (await fetch("/api/spaces")).json()) as { id: string }[];
  });
  const body = { provider: "google", kind: "personal", space_id: spaces[0]?.id };
  const added = await write<{ value: { id: string } }>(jess, "POST", "/api/connections", body);
  const connection = `/api/connections/${added.value.id}`;
  await saveSecret(jess, `${connection}/client/fields`, JSON.stringify(APP));
  if (mail) await write(jess, "PUT", `${connection}/mail`, mail);
  const signIn = await write<{ address: string }>(jess, "POST", `${connection}/sign-in`);
  expect(signIn.address.startsWith(GOOGLE)).toBe(true);

  await jess.goto(signIn.address);
  await jess.locator(`button[value="${account}"]`).click();
  await expect(jess).toHaveURL(`/settings/connections?connected=${added.value.id}`);
  return connection;
}

/** Connected, and its test over, which finds the Jess calendar or makes it. `calendar`: its id at Google. */
export async function connectAndTest(jess: Page, account = ACCOUNT) {
  const connection = await connect(jess, account);
  // The worker looks for accounts to read every 15 seconds, then reads the calendars
  await expect(jess.getByRole("heading", { name: "It works" })).toBeVisible({ timeout: 45_000 });
  const path = `${connection}/jess-calendar`;
  const { value } = await write<{ value: Setup }>(jess, "POST", path);
  expect(value.state).toBe("ready");
  return { connection, calendar: value.calendar_id };
}
