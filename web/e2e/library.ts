// The scripts the journeys keep, and the chats that lead to them (docs/as-built/scripts.md). The models' answers are
// invented; the checks and the runs are real, in the sandbox.

import type { Page } from "@playwright/test";

import { expect } from "./journey";
import type { Models } from "./models";

type Replies = Parameters<Models["next"]>;

/** The checks run in the sandbox: format, lint, types and tests, one after the other. */
export const CHECKED = { timeout: 60_000 };

/** The two files of a script that counts, whose `run` is this body. `tests`: the body of each test, by its name. */
export function counts(body: string, tests: Record<string, string>) {
  const code = `"""Counts the eggs of a line."""

from pydantic import BaseModel


class Given(BaseModel):
    text: str


class Answer(BaseModel):
    eggs: int


def run(given: Given) -> Answer:
    return Answer(eggs=${body})
`;
  const cases = Object.entries(tests).map(
    ([name, test]) => `\n\ndef test_${name}() -> None:\n    ${test}\n`,
  );
  return [
    { path: "library/scripts/eggs.py", text: code },
    {
      path: "library/scripts/eggs_test.py",
      text: `from library.scripts.eggs import Given, run\n${cases.join("")}`,
    },
  ];
}

/** It reads a number alone, and breaks on "12 eggs". */
export const PLAIN = { a_number: 'assert run(Given(text="12")).eggs == 12' };
export const EGGS = counts("int(given.text)", PLAIN);

/** Something asked in a new chat, from the question to the reply. The last of `replies` is what it says. */
export async function ask(
  jess: Page,
  models: Models,
  question: string,
  reply: string,
  ...calls: Replies
): Promise<void> {
  await models.next(...calls);
  await jess.goto("/today");
  await jess.getByRole("textbox", { name: "Ask Jess" }).fill(question);
  await jess.getByRole("textbox", { name: "Ask Jess" }).press("Enter");
  await expect(jess.getByRole("paragraph").filter({ hasText: reply })).toBeVisible(CHECKED);
}

/** The script `eggs` is written in a chat, and in use. */
export async function keepEggs(jess: Page, models: Models): Promise<void> {
  const reply = "I count them with a script from now on.";
  const wrote = { calls: "scripts_write", arguments: { files: EGGS, why: "count the eggs" } };
  await ask(jess, models, "Write a script that counts eggs", reply, wrote, { says: reply });
}
