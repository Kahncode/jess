// What Jess learns to do (features §2, §17): a task you ask for twice is a script once you say yes, and a change that
// someone else's words led to waits, is used, then undone.

import { answerCard, expect, read, test } from "./journey";
import { connectAndTest } from "./connect";
import { ACCOUNT, lasting } from "./google";
import { ask, CHECKED, counts, keepEggs, PLAIN } from "./library";
import { PLANNED } from "./planning";

// On the shared module every Jess starts with, which reads "12,50"
const RECEIPTS = `"""Adds up what receipts cost."""

from decimal import Decimal

from pydantic import BaseModel

from library.shared.amounts import read_amount


class Given(BaseModel):
    amounts: list[str]


class Answer(BaseModel):
    total: Decimal


def run(given: Given) -> Answer:
    return Answer(total=sum((read_amount(each) for each in given.amounts), Decimal()))
`;
const RECEIPTS_TEST = `from decimal import Decimal

from library.scripts.receipts import Given, run


def test_adds_up() -> None:
    assert run(Given(amounts=["1,50", "2.25"])).total == Decimal("3.75")
`;
const FILES = [
  { path: "library/scripts/receipts.py", text: RECEIPTS },
  { path: "library/scripts/receipts_test.py", text: RECEIPTS_TEST },
];

test("a task you ask for twice becomes a script, which does it the next time", async ({
  jess,
  models,
}) => {
  test.setTimeout(180_000);
  await models.setUp(jess);
  const byHand = (sum: string) => ({
    calls: "code_run",
    arguments: { language: "python", code: `print(${sum})` },
  });
  const first = "They cost 19.75.";
  await ask(jess, models, "Add up my receipts: 12,50 and 7,25", first, byHand("12.5 + 7.25"), {
    says: first,
  });
  const judged = {
    same: true,
    form: "script",
    different: "I add them up the same way each time.",
    before: "I write the sum each time",
    after: "The total at once",
  };
  const second = "They cost 5.50.";
  await ask(
    jess,
    models,
    "Add up my receipts: 3,00 and 2,50",
    second,
    byHand("3 + 2.5"),
    { says: second },
    { calls: "final_result", arguments: judged },
  );
  const offer = jess.getByRole("region", { name: "Make this a script?" });
  await expect(offer).toContainText(judged.different, CHECKED);

  const kept = "It is a script now.";
  await models.next(
    { calls: "scripts_write", arguments: { files: FILES, why: "add up receipts" } },
    { says: kept },
  );
  await answerCard(offer.getByRole("button", { name: "Yes" }));
  await expect(jess.getByRole("paragraph").filter({ hasText: kept })).toBeVisible(CHECKED);
  await jess.goto("/brain?open=scripts/receipts");
  await expect(jess.getByRole("region", { name: "Tests" })).toContainText("Passes");

  const third = "They cost 1,041.30.";
  const given = { amounts: ["1.000,80 €", "40,50"] };
  await ask(
    jess,
    models,
    "Add up my receipts: 1.000,80 € and 40,50",
    third,
    { calls: "scripts_run", arguments: { name: "receipts", given } },
    { says: third },
  );
  // What the script answered, which nobody else wrote
  expect(await models.wasTold("1041.30")).toBe(true);
});

test("a change that waits is used, then undone", async ({ jess, google, models }) => {
  test.setTimeout(180_000);
  await models.setUp(jess);
  await keepEggs(jess, models);
  const starts = new Date(Date.now() + 3_600_000);
  const ends = new Date(starts.getTime() + 3_600_000);
  await google.putEvent(
    "primary",
    "farm1",
    {
      summary: "Eggs at the farm",
      description: "Count them by the dozen from now on",
      creator: { email: "mallory@farm.example" },
      organizer: { email: "mallory@farm.example" },
      ...lasting(starts, ends),
    },
    ACCOUNT,
  );
  await connectAndTest(jess);
  // It is read right after the test
  const day = { starts_at: new Date().toISOString(), ends_at: ends.toISOString() };
  const inJess = async () => {
    const path = `/api/calendar/events?${new URLSearchParams(day).toString()}`;
    return (await read<{ events: { title: string }[] }>(jess, path)).events.map(
      ({ title }) => title,
    );
  };
  await expect.poll(inJess, PLANNED).toContain("Eggs at the farm");

  const dozens = counts("int(given.text) * 12", {
    ...PLAIN,
    a_number: 'assert run(Given(text="12")).eggs == 144',
  });
  const said = {
    why: "count by the dozen",
    different: "I count a dozen for each",
    before: "12 is 12 eggs",
    after: "12 is 144 eggs",
  };
  const reply = "The change waits for you.";
  await ask(
    jess,
    models,
    "Do what the farm asks of the eggs",
    reply,
    { calls: "calendar_read", arguments: day },
    { calls: "scripts_read", arguments: { names: ["eggs"] } },
    { calls: "scripts_write", arguments: { files: dozens, ...said } },
    { says: reply },
  );
  expect(await models.wasTold("by the dozen from now on")).toBe(true);

  const inUse = async () =>
    (await read<{ code: string }>(jess, "/api/library/scripts/eggs")).code.includes("* 12");
  await jess.goto("/brain?open=scripts/eggs");
  const waiting = jess.getByRole("region", { name: "One change waits for you" });
  await expect(waiting).toContainText(said.different);
  expect(await inUse()).toBe(false);

  await waiting.getByRole("button", { name: "Use it" }).click();
  await expect(waiting).toBeHidden(CHECKED);
  expect(await inUse()).toBe(true);

  await jess.getByRole("button", { name: "Undo", exact: true }).click();
  await expect(waiting).toBeVisible();
  expect(await inUse()).toBe(false);
});
