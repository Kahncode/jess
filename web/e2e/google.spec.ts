// The stack reaches the fake Google, and only that one: a sign-in through its page, then a read through `secrets`.

import { connect } from "./connect";
import { expect, test, write } from "./journey";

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
  const connection = await connect(jess);

  const working = await write<Tried>(jess, "POST", `${connection}/test`);
  expect(working.value.problem).toBeNull();
  expect(working.value.connection.calendars).toHaveLength(4);
  await google.switch({ switched_off: ["calendar"] });
  const off = await write<Tried>(jess, "POST", `${connection}/test`);
  expect(off.value.problem?.problem).toBe("api_switched_off");
});
