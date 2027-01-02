// The plan's words (plan-week-1-panes.js): why nothing was planned, and why a task didn't fit.

import { ApiError } from "@/api/client";
import type { Formatter } from "@/lib/format";
import { shortWhen } from "@/routes/inbox/plan-words";
import { spokenWhen } from "@/routes/inbox/time-words";
import { listed, unmetWords } from "@/routes/projects/when/words";
import { dueDay, length } from "@/routes/projects/words";
import type { Rule } from "@/routes/rules/data";
import { capital, subjectOf, wordsOf } from "@/routes/rules/words";
import type { Window } from "@/routes/windows/data";
import { addDays } from "../data";
import type { LeftOut, PlanRun, Refusal } from "./data";

export const FAILED = "That didn't go through. Try again.";
export const CUT_SHORT = "Planning was cut short, so nothing changed. Try again.";

const quoted = (names: readonly string[]) => listed(names.map((name) => `"${name}"`));

function unreadText({ unread }: Refusal): string {
  const names = unread.map(({ calendar, account }) =>
    calendar ? `your ${calendar} calendar` : account ? `the calendars of ${account}` : "a calendar",
  );
  return `I can't read ${listed([...new Set(names)]) || "a calendar"}, so I planned nothing.`;
}

/** Why a run planned nothing. */
export function refusedText(refusal: Refusal): string {
  switch (refusal.why) {
    case "calendar_unread":
      return unreadText(refusal);
    case "no_time_zone":
      return "I don't know your time zone, so I planned nothing. Set it in Settings, You.";
    case "no_jess_calendar":
      return "The calendar I write your plan in isn't set up. Set it up in Settings, Connections.";
    case "write_failed": {
      const left = refusal.left.map(({ title }) => title);
      return left.length
        ? `I couldn't write the plan to Google, and couldn't put back ${quoted(left)}. Check ${left.length > 1 ? "them" : "it"} there.`
        : "I couldn't write the plan to Google, so I put everything back as it was. Try again.";
    }
    case "kept_changing":
      return "Something changed each time while I was planning, so I planned nothing. Try again.";
    case "no_longer_free":
      return "That time is taken now, so nothing changed.";
    case "rule_unanswered":
      return `Your rule “${refusal.rule?.words ?? ""}” didn't work, so your plan stays as it is. Turn it off in Schedule rules to plan without it.`;
    case "failed":
      return "Something went wrong, so I planned nothing. Try again.";
  }
}

/** Why a run that ended planned nothing. */
export const endedText = (run: PlanRun) => (run.refusal ? refusedText(run.refusal) : CUT_SHORT);

const REFUSED: Record<string, string> = {
  nothing_to_keep: "I can't shorten that day: it is over, or your limit is a strict one now.",
  planning_now: "I'm planning already. Try again in a moment.",
  no_time_zone: "I don't know your time zone. Set it in Settings, You.",
  no_exception: "That rule doesn't take exceptions any more, or this task is finished.",
  finished: "This task is finished.",
  item_dropped: "This task was dropped.",
  not_found: "It was removed meanwhile.",
  updating: "I'm updating. Try again once I'm back.",
};

/** Why a press was refused. */
export const pressText = (error: unknown) =>
  (error instanceof ApiError ? REFUSED[error.code ?? ""] : undefined) ?? FAILED;

// Due within these days, today included, it is to look at now
const NEAR = 6;

export const isSoon = (format: Formatter, { due }: LeftOut, now: Date) =>
  due !== null && due <= addDays(format.dayKey(now), NEAR);

/** "1 h, due Friday", "30 min, no due date", "No length yet". */
export function factsOf(format: Formatter, { minutes, due }: LeftOut, now: Date): string {
  const long = minutes === null ? "No length yet" : length(minutes);
  if (due === null) return minutes === null ? long : `${long}, no due date`;
  const day = dueDay(format, due, now);
  return `${long}, due ${/^(To|Yester)/.test(day) ? day.toLowerCase() : day}`;
}

export interface Known {
  titles: Readonly<Record<string, string>>;
  rules: readonly Rule[];
  windows: readonly Window[];
}

/** A rule as Settings lists it: "Contoso, only in Work". */
function ruleText(format: Formatter, rule: Rule, windows: readonly Window[]): string {
  const subject = subjectOf(rule);
  const { says, value } = wordsOf(format, rule.parameters, windows, subject === null);
  return subject ? `${subject}, ${says} ${value}` : capital(`${says} ${value}`);
}

const named = (format: Formatter, ids: readonly string[], { rules, windows }: Known) =>
  rules.filter(({ id }) => ids.includes(id)).map((rule) => ruleText(format, rule, windows));

function reasonOf(format: Formatter, left: LeftOut, known: Known): string {
  switch (left.why) {
    case "no_length":
      return "I can't plan it until I know how long it takes.";
    case "waits": {
      const titles = left.waits_for.flatMap((id) => known.titles[id] ?? []);
      if (!titles.length) return "It comes after something that has no time yet.";
      return `It comes after ${quoted(titles)}, which ${titles.length > 1 ? "have" : "has"} no time yet.`;
    }
    case "not_allowed":
      if (left.unmet)
        return `${capital(unmetWords(left.unmet, "in the weeks I plan"))}, so I haven't planned it.`;
      return "There isn't enough time left when it can happen.";
    case "busy":
      return "Your appointments take the time when it can happen.";
    case "rules": {
      const rules = named(format, left.rules, known);
      if (!rules.length) return "Your rules leave no time for it.";
      return `Your rule${rules.length > 1 ? "s" : ""} ${quoted(rules)} ${rules.length > 1 ? "leave" : "leaves"} no time for it.`;
    }
    case "full":
      return "What matters more takes the time there is.";
  }
}

/** Why it didn't fit, then the one exception that would do. */
export function whyLeft(format: Formatter, left: LeftOut, known: Known): string {
  const reason = reasonOf(format, left, known);
  const way = left.exception;
  if (!way || !left.ways_out.includes("allow_exception")) return reason;
  const [rule] = named(format, [way.rule_id], known);
  const breaks = rule ? `your rule "${rule}"` : "one of your rules";
  // The rule that leaves no time and the one to break are often the same
  const first = left.why === "rules" ? "" : `${reason} `;
  return `${first}${capital(spokenWhen(format, way.starts_at))} would do, but that breaks ${breaks}.`;
}

export { quoted, shortWhen, spokenWhen };
