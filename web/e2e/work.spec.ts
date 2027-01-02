// The work Jess takes (features §9): an offer on a task of yours, allowed for good with its tick, what it made with a
// choice left, followed on the task's page without a reload, and the permission taken back in Settings.

import { answerCard, expect, test } from "./journey";
import { addTask, PLANNED } from "./planning";
import { settleTasks } from "./stack";

const TASK = "Renew the car insurance";
const OFFER = "Should I compare three insurers?";
const CHOICE = "Which insurance do you want?";

test("you say yes to an offer, choose from what it made, and take the permission back", async ({
  jess,
  models,
}, { project }) => {
  test.setTimeout(240_000);
  await models.setUp(jess);
  const kind = { name: "compare offers", belongs: "Prices and conditions to choose from" };
  const offer = { does: "compare three insurers", asks_before: "sign anything", new_kind: kind };
  const options = [
    { key: "first", label: "The first", suggested: true },
    { key: "mine", label: "Keep mine", suggested: false },
  ];
  await models.next(
    { calls: "final_result", arguments: { offer } },
    {
      calls: "final_result",
      arguments: {
        how: "needs_you",
        ready: true,
        result: "Two are better than yours.",
        question: { template: "choose", title: CHOICE, options },
      },
    },
    { calls: "final_result", arguments: { how: "done", result: "The form is filled in." } },
  );
  const id = await addTask(jess, TASK, 30, { space: "Personal" });
  const openCard = async (title: string) => {
    await jess.goto("/inbox");
    if (project.name === "phone") await jess.getByRole("button", { name: "All" }).click();
    await jess.getByRole("button", { name: title }).click();
    return jess.getByRole("region", { name: title });
  };

  // The worker has seen the task, then its words stayed the same for a while
  await expect(async () => {
    settleTasks();
    const { no_rush } = await jess.evaluate(
      async () => (await (await fetch("/api/decisions")).json()) as { no_rush: { kind: string }[] },
    );
    expect(no_rush.some((card) => card.kind === "work.offer")).toBe(true);
  }).toPass({ timeout: 90_000, intervals: [5_000] });

  const offered = await openCard(OFFER);
  await offered.getByRole("checkbox", { name: /^Don't ask again to compare offers/ }).check();
  await answerCard(offered.getByRole("button", { name: /^Do it/ }));

  await jess.goto(`/projects/${id}`);
  const made = jess.getByRole("region", { name: "What I made" });
  await expect(made.getByText("Two are better than yours.")).toBeVisible(PLANNED);
  await expect(jess.getByText("I need your answer.")).toBeVisible(PLANNED);

  const chosen = await openCard(CHOICE);
  await expect(jess.getByRole("heading", { name: "What I found" })).toBeVisible();
  await answerCard(chosen.getByRole("button", { name: /^The first/ }));
  await jess.goto(`/projects/${id}`);
  await expect(made.getByText("The form is filled in.")).toBeVisible(PLANNED);

  await jess.goto("/settings/what-i-can-do-alone?open=work");
  const level = jess.getByRole("group", { name: "Compare offers, Personal" });
  await expect(level.getByRole("button", { name: "Tell me after" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await level.getByRole("button", { name: "Ask me" }).click();
  await expect(jess.getByText("Nothing here happens without your yes.")).toBeVisible();
});
