// The form of when it can happen, while it is filled in. What the item leaves to what is above it is null, so it is
// saved as inherited, never as a copy.

import type { Rule, Strength } from "@/routes/rules/data";
import { lengthOf, WEEK } from "@/routes/rules/draft";
import type { CanHappen, ItemHours } from "./data";
import { type OpenTimes, openTimesOf, weeklyOf } from "./opening";

export interface Draft {
  windows: readonly string[] | null;
  days: readonly number[] | null;
  /** Its weekly limit; both empty for none. */
  hours: string;
  minutes: string;
  /** Null while its hours and its weekly limit differ: each keeps its own until you choose one for both. */
  strength: Strength | null;
  open: OpenTimes[];
  zone: string;
  /** The opening hours were changed: only then are they saved. */
  opened: boolean;
}

/** The opening hours the form changes: those of its place, or its own. Those of a kind of work are set apart. */
export const reachedOf = (found: CanHappen) =>
  found.theirs.find(({ mode, person }) => !mode && !person);

/** What the item says now. `rules`: its own; `zone`: yours, for opening hours not set yet. */
export function draftOf(found: CanHappen, rules: readonly Rule[], zone: string): Draft {
  const hours = rules.find(({ parameters }) => parameters.kind === "hours");
  const limit = rules.find(({ parameters }) => parameters.kind === "limit_week");
  const said = hours?.parameters.kind === "hours" ? hours.parameters : null;
  const week = limit?.parameters.kind === "limit_week" ? limit.parameters.minutes : 0;
  const reached = reachedOf(found);
  const differ = hours && limit && hours.strength !== limit.strength;
  return {
    windows: said?.windows.length ? said.windows : null,
    days: said?.days ?? null,
    hours: week >= 60 ? String(Math.floor(week / 60)) : "",
    minutes: week % 60 ? String(week % 60) : "",
    // As strict as what it follows, until you say otherwise
    strength: differ
      ? null
      : ((hours ?? limit)?.strength ?? found.above.windows.strength ?? "when_possible"),
    open: reached ? openTimesOf(reached.hours) : [],
    zone: reached?.time_zone ?? zone,
    opened: false,
  };
}

function theirsOf(draft: Draft, found: CanHappen): ItemHours["theirs"] | string {
  if (!draft.opened) return null;
  if (!draft.open.length) return { opening: null };
  const weekly = weeklyOf(draft.open);
  if (typeof weekly === "string") return weekly;
  const dates = reachedOf(found)?.hours.dates ?? [];
  return { opening: { time_zone: draft.zone, hours: { weekly, dates } } };
}

/** What to save, or what is wrong with it. */
export function hoursOfDraft(draft: Draft, found: CanHappen): ItemHours | string {
  if (draft.windows?.length === 0) return "Choose at least one of your windows.";
  if (draft.days?.length === 0) return "Choose at least one day.";
  const typed = Boolean(draft.hours || draft.minutes);
  const limit = typed ? lengthOf(draft, WEEK) : null;
  if (typed && !limit) return "A week has 168 hours. For no limit, leave both empty.";
  const theirs = theirsOf(draft, found);
  if (typeof theirs === "string") return theirs;
  return {
    windows: [...(draft.windows ?? [])],
    days: draft.days && [...draft.days],
    week_minutes: limit,
    strength: draft.strength,
    theirs: theirs ?? null,
  };
}
