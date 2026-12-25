// The OpenRouter key's guide (setup-onboarding-1.js; tech §4.3): a little credit, a key, then a test that spends nothing.
// Each address is one OpenRouter's documentation gives.

import type { Guide, GuideTest, Results } from "@/guides/guide";

export type OpenRouterField = "key";
export type OpenRouterCheck = "key" | "credit";
export type OpenRouterProblem = "key_refused" | "no_credit" | "key_limit_reached" | "no_answer";

const SETTINGS = "https://openrouter.ai/settings";
const credit = { text: "credit", href: `${SETTINGS}/credits` };
const keys = { text: "Keys", href: `${SETTINGS}/keys` };
const privacy = { text: "privacy settings", href: `${SETTINGS}/privacy` };

const TEST: GuideTest<OpenRouterCheck, OpenRouterProblem> = {
  button: "Check the key",
  checks: {
    key: { text: "The key works" },
    credit: { text: "It can pay for what I ask" },
  },
  problems: {
    key_refused: {
      text: "OpenRouter doesn't know this key",
      note: ["Make another in ", keys, ", as in step 1, then check it here."],
      step: 1,
    },
    no_credit: {
      text: "Your OpenRouter account has no credit left",
      note: ["Add a little ", credit, ", then check the key again."],
      step: 1,
    },
    key_limit_reached: {
      text: "This key has used all of its own limit",
      note: ["Raise the key's limit in ", keys, ", then check it again."],
      step: 1,
    },
    no_answer: {
      text: "OpenRouter didn't answer as it should",
      note: "Wait a minute, then check the key of step 2 again.",
      step: 2,
    },
  },
};

export const OPENROUTER_GUIDE: Guide<OpenRouterField, OpenRouterCheck, OpenRouterProblem> & {
  test: typeof TEST;
} = {
  id: "openrouter",
  name: "OpenRouter",
  steps: [
    {
      title: "Make a key at OpenRouter",
      line: [
        "Add a little ",
        credit,
        ", then make a key in ",
        keys,
        ". Which companies may see your data is in its ",
        privacy,
        ".",
      ],
    },
    { title: "Bring it here", fields: [{ id: "key", label: "Key", secret: true }] },
  ],
  test: TEST,
};

// The refusals of the key's test (jess/api/models.py)
const PROBLEMS: Readonly<Record<string, OpenRouterProblem>> = {
  key_refused: "key_refused",
  no_credit: "no_credit",
  key_limit_reached: "key_limit_reached",
  no_answer: "no_answer",
  prices_unread: "no_answer",
};

/** What a refused test found, check by check; null when it isn't about the key. */
export function resultsOf(code: string | null): Results<OpenRouterCheck, OpenRouterProblem> | null {
  const problem = PROBLEMS[code ?? ""];
  if (!problem) return null;
  const accepted = problem === "no_credit" || problem === "key_limit_reached";
  return { key: accepted ? null : problem, credit: problem };
}
