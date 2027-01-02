// What the pages of skills and scripts say (docs/brand/voice.md; jess-brain-2-skills.js, jess-brain-1-files.js).

import { ApiError } from "@/api/client";
import type { Formatter } from "@/lib/format";
import type { Draft, ScriptPage, SkillPage } from "./data";

/** "once", "twice", "11 times". */
export const times = (count: number): string =>
  count === 1 ? "once" : count === 2 ? "twice" : `${String(count)} times`;

const failed = (count: number, word: string) => (count ? `, ${word} ${times(count)}` : "");

function origin({ shipped, yours }: SkillPage): string {
  if (!shipped) return "Skill";
  return yours ? "Skill, came with me, changed since" : "Skill, came with me";
}

/** "Skill, used 11 times, went wrong twice. Changed on 12/12/26". */
export function skillLine(format: Formatter, page: SkillPage): string {
  if (!page.text) return "Skill, not in use";
  const used = page.uses ? `used ${times(page.uses)}` : "not used yet";
  return `${origin(page)}, ${used}${failed(page.failed, "went wrong")}. Changed on ${format.date(page.changed_at)}`;
}

/** "Script, no model needed. Ran 214 times, failed twice". */
export function scriptLine(page: ScriptPage): string {
  if (page.code === null) return "Script, not in use";
  const ran = page.ran ? `Ran ${times(page.ran)}${failed(page.failed, "failed")}` : "Not run yet";
  return `Script, ${page.asks_model ? "a model decides part of it" : "no model needed"}. ${ran}`;
}

/** What you decided of it, under its name. `space`: the name of the one it is for. */
export function decidedLine(
  { pinned, locked }: { pinned: boolean; locked: boolean },
  space: string | undefined,
  parked: boolean,
): string {
  return [
    pinned && "Pinned.",
    locked && "Locked: only you change it.",
    space && `Only for ${space}.`,
    parked && "Parked: not used for 90 days. I bring it back when it is needed.",
  ]
    .filter(Boolean)
    .join(" ");
}

export const answerWord = (answer: boolean | number | string): string =>
  answer === true ? "yes" : answer === false ? "no" : String(answer);

export const testsWord = (count: number) => `${String(count)} ${count === 1 ? "test" : "tests"}`;

/** Why a change waits, after Jess's own reason. */
export function whyAsked({
  from_outside,
  of_release,
}: Pick<Draft, "from_outside" | "of_release">): string {
  if (of_release) return "Until you choose, I use yours as it was.";
  if (from_outside) return "I learned this from someone else's words, so I ask first.";
  return "";
}

const REFUSED: Record<string, string> = {
  not_found: "It isn't there any more: it was used or dropped, or its page is gone.",
  draft_outdated:
    "The page changed since, in the same place, so I can't put this change there. Drop it, or ask me to write it again.",
  edit_waits: "Your own change isn't in use yet, and this would write over it. Mend yours first.",
  locked: "It is locked. Unlock it first.",
  checks_failed: "It doesn't pass its checks as things are now, so nothing changed.",
  not_checked: "The scripts changed while I checked it. Try again.",
  library_changed: "The scripts changed while I checked it. Try again.",
  changed_meanwhile: "This changed since you opened it. Here it is as it is now.",
  updating: "I'm updating, so nothing can change until I'm back.",
  library_unavailable: "I can't reach the files of skills and scripts. Try again.",
  no_sandbox: "I can't run the checks right now, so nothing changed. Try again later.",
};

/** The problems of a skill over a limit, as sentences. */
export function skillProblem(problem: string): string {
  const said = problem.trim();
  return `${said.slice(0, 1).toUpperCase()}${said.slice(1)}${/[.!?]$/.test(said) ? "" : "."}`;
}

/** Why something was refused; what is typed is still there. */
export function refusal(error: unknown): string {
  if (!(error instanceof ApiError)) return "That didn't go through. Try again.";
  if (error.code === "bad_skill") {
    const { problems = [] } = error.body as { problems?: string[] };
    return `It can't be used like this. ${problems.map(skillProblem).join(" ")}`;
  }
  return REFUSED[error.code ?? ""] ?? "That didn't go through. Try again.";
}
