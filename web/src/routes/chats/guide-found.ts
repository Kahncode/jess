// What a guide's last test found, in the guide's own words, and the step that fixes it.

import type { Guide } from "@/guides/guide";

/** What a guide's last test found, by check: a problem, or null once it passed. */
export type TestResults = Readonly<Record<string, string | null>>;

export interface Found {
  /** In the app's words, for Jess. */
  words: string | null;
  /** The step that fixes the first problem. */
  step: number | null;
}

/** What the test found, as the guide says it. */
export function foundBy(guide: Guide, results: TestResults | null | undefined): Found {
  const { test } = guide;
  if (!results || "none" in test) return { words: null, step: null };
  const said = Object.entries(results).map(([check, problem]) =>
    problem === null ? test.checks[check]?.text : test.problems[problem]?.text,
  );
  const failed = Object.values(results).find((problem) => problem !== null);
  return {
    words: [...new Set(said.filter((each) => each !== undefined))].join(". ").slice(0, 1000),
    step: failed ? (test.problems[failed]?.step ?? null) : null,
  };
}
