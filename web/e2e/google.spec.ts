// The stack reaches the fake Google, and only that one: a sign-in through its page, then a read through `secrets`.
// Through Jess's API, as no screen connects an account yet (#105).

import { ACCOUNT, APP } from "./google";
import { expect, test, write } from "./journey";
import { GOOGLE } from "./stack";

interface Tried {
  value: {
    connection: { name: string; calendars: unknown[] };
    problem: { problem: string } | null;
  };
}

test("Jess signs in at Google and reads its calendars, until its API is off", async ({
  jess,
  google,
}) => {
  const spaces = await jess.evaluate(async () => {
    return (await (await fetch("/api/spaces")).json()) as { id: string }[];
  });
  const account = { provider: "google", kind: "personal", space_id: spaces[0]?.id };
  const added = await write<{ value: { id: string } }>(jess, "POST", "/api/connections", account);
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
  await jess.locator(`button[value="${ACCOUNT}"]`).click();
  await expect(jess).toHaveURL(`/settings/connections?connected=${added.value.id}`);

  const working = await write<Tried>(jess, "POST", `${connection}/test`);
  expect(working.value.problem).toBeNull();
  expect(working.value.connection.calendars).toHaveLength(4);
  await google.switch({ switched_off: ["calendar"] });
  const off = await write<Tried>(jess, "POST", `${connection}/test`);
  expect(off.value.problem?.problem).toBe("api_switched_off");
});
