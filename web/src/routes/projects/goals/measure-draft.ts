// How a goal is measured, as it is being typed: from the measure it has, and to the one that is sent.

import type { Schemas } from "@/api/client";
import type { Measure, NewMeasure } from "./data";

/** `tool`: a connected app, which only keeps what was set in a chat or on a card. `work`: no measure of its own. */
export type How = "asked" | "derived" | "page" | "tool" | "work";

export interface MeasureDraft {
  how: How;
  name: string;
  unit: string;
  start: string;
  target: string;
  asked: Schemas["ReviewRhythm"];
  page: string;
  every: number;
  tool: Pick<Measure, "tool_id" | "arguments"> | null;
}

const A_DAY = 24 * 60;

export const EMPTY: MeasureDraft = {
  how: "asked",
  name: "",
  unit: "",
  start: "",
  target: "",
  asked: "weekly",
  page: "",
  every: A_DAY,
  tool: null,
};

function howOf(measure: Measure): How {
  if (measure.method !== "script") return measure.method;
  return measure.page ? "page" : "tool";
}

export function draftOf(measure: Measure, target: number): MeasureDraft {
  const { name, unit, start, asked_every: asked, page, every_min: every } = measure;
  return {
    how: howOf(measure),
    name,
    unit: unit ?? "",
    start: start === null ? "" : String(start),
    target: String(target),
    asked: asked ?? EMPTY.asked,
    page: page ?? "",
    every: every ?? EMPTY.every,
    tool: measure.tool_id ? { tool_id: measure.tool_id, arguments: measure.arguments } : null,
  };
}

const startOf = ({ start }: MeasureDraft) => (start.trim() ? Number(start) : null);

/** Why it can't be sent yet, for what the fields themselves don't refuse. */
export function problemOf(draft: MeasureDraft): string | null {
  if (draft.how === "work") return null;
  const start = startOf(draft) ?? (draft.how === "derived" ? 0 : null);
  return start === Number(draft.target) ? "The target has to differ from where it starts." : null;
}

/** As the API takes it; null for the work done, which is no measure. */
export function measureOf(draft: MeasureDraft): NewMeasure | null {
  if (draft.how === "work") return null;
  const of = {
    asked: { method: "asked", asked_every: draft.asked },
    derived: { method: "derived" },
    page: { method: "script", page: draft.page.trim(), every_min: draft.every },
    tool: { method: "script", every_min: draft.every, ...draft.tool },
  } as const;
  return {
    name: draft.name.trim(),
    unit: draft.unit.trim() || null,
    start: startOf(draft),
    target: Number(draft.target),
    ...of[draft.how],
  };
}
