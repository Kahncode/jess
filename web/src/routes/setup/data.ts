// What the onboarding reads: its progress, whether each step is done, where the wizard continues, and what a release
// added since you finished.

import { useQueries } from "@tanstack/react-query";

import type { Schemas } from "@/api/client";
import type { Progress } from "@/routes/setup/progress";
import { FEATURES, SETUP_STEPS } from "@/routes/setup/steps";
import type { DoneWhen, Feature, SetupStep } from "@/routes/setup/step";
import { inOrder } from "@/shell/registry";

export type News = Schemas["News"];

/** The steps everyone has, in order: all that is known before you sign in. */
export function stepsForAll(): SetupStep[] {
  return inOrder(SETUP_STEPS).filter(({ when }) => !when);
}

/**
 * The steps that are for you, in order; undefined while that is read. One whose data can't be read is left out rather
 * than hold up the others.
 */
export function useSetupSteps(): SetupStep[] | undefined {
  // Read when asked, so a step added in a test is in them
  const steps = inOrder(SETUP_STEPS);
  const checks = steps.flatMap(({ when }) => (when ? [when] : []));
  const results = useQueries({ queries: checks.map(({ query }) => query) });
  const read = checks.map((check, i) => ({ check, result: results[i] }));
  if (read.some(({ result }) => result?.isPending)) return undefined;
  const forYou = new Set(
    read.flatMap(({ check, result }) =>
      result?.data !== undefined && check.is(result.data) ? [check] : [],
    ),
  );
  return steps.filter(({ when }) => !when || forYou.has(when));
}

/** The keys of these steps and of every feature: what finishing marks as met. */
export function setupKeys(steps: readonly SetupStep[]): string[] {
  return [...steps.map((step) => step.id), ...FEATURES.map((f) => `feature:${f.id}`)];
}

/** What each check's data says, in their order: undefined while it is read, true for no check. */
function useChecked(all: readonly (DoneWhen | null)[]): (boolean | undefined)[] {
  const checks = all.filter((check) => check !== null);
  const results = useQueries({ queries: checks.map((check) => check.query) });
  return all.map((check) => {
    if (!check) return true;
    const data = results[checks.indexOf(check)]?.data;
    return data === undefined ? undefined : check.is(data);
  });
}

/** Whether each step is done, in their order: undefined while its data is read. */
export function useStepsDone(steps: SetupStep[]): (boolean | undefined)[] {
  return useChecked(steps.map(({ done }) => done));
}

/** The features worth trying that are for you; undefined while that is read. */
export function useFeatures(): Feature[] | undefined {
  const forYou = useChecked(FEATURES.map(({ when }) => when ?? null));
  return forYou.includes(undefined) ? undefined : FEATURES.filter((_, i) => forYou[i]);
}

/**
 * Where the wizard continues: the first step neither done nor skipped, else the last, whose button finishes it. Null
 * while something is still read.
 */
export function placeOf(
  steps: SetupStep[],
  done: (boolean | undefined)[],
  progress: Progress | undefined,
): SetupStep | null {
  if (!progress || done.includes(undefined)) return null;
  const open = steps.find((step, i) => !done[i] && progress.marks[step.id] !== "skipped");
  return open ?? steps.at(-1) ?? null;
}

/** Once you finished: a card for each step not done and each feature you never met, with its words. */
export function newsOf(
  steps: SetupStep[],
  done: (boolean | undefined)[],
  features: readonly Feature[] | undefined,
  progress: Progress | undefined,
): News[] | null {
  if (!progress?.finished_at || !features || done.includes(undefined)) return null;
  const unmet = (key: string) => !(key in progress.marks);
  const fromSteps = steps
    .filter((step, i) => !done[i] && unmet(step.id))
    .flatMap(({ id, title, news }) =>
      news === false ? [] : [{ key: id, title: news?.title ?? title, line: news?.line ?? null }],
    );
  const fromFeatures = features
    .filter((f) => unmet(`feature:${f.id}`))
    .map((f) => ({
      key: `feature:${f.id}`,
      title: f.title,
      line: f.line ?? null,
    }));
  return [...fromSteps, ...fromFeatures];
}

// The kind of the card of something new, and its answer that opens the step (jess/commands/onboarding/news.py)
const NEW_SETUP = "onboarding.new";
const SET_UP = "set-up";

/** The step "Set it up" on a card about something new opens: its own, or its feature's; null for any other answer. */
export function opensStep(
  card: { kind: string; matter_key: string },
  answer: { template: string; option?: string },
): string | null {
  if (card.kind !== NEW_SETUP || answer.option !== SET_UP) return null;
  const key = card.matter_key.replace(/^onboarding:/, "");
  const feature = FEATURES.find((f) => `feature:${f.id}` === key);
  return feature ? feature.step : key;
}

/** The step's address in the wizard; with `then`, that step alone, then back there. */
export function stepAddress(id: string, then?: string): string {
  return then ? `/setup/${id}?then=${encodeURIComponent(then)}` : `/setup/${id}`;
}
