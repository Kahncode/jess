// What the parts of the week's calendar share (week.tsx, week-day.tsx): what an entry's look depends on, as attributes.

import type { CSSProperties } from "react";

import type { WeekEntry } from "@/components/week-types";

export type Styled = CSSProperties & Record<`--${string}`, string>;
export const px = (value: number) => `${String(value)}px`;

export const attributes = (entry: WeekEntry, open: boolean) => ({
  type: "button" as const,
  "aria-label": entry.label,
  "aria-current": open ? true : undefined,
  "data-stale": entry.stale ? true : undefined,
  "data-faded": entry.faded ? true : undefined,
  "data-clash": entry.clash ? true : undefined,
  "data-entry": entry.id,
});
