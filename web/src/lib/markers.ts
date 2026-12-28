// The dates, times and amounts in what a model wrote (tech §4.2, jess/agents/markers.py): it marks each with its plain
// value, `{{date:2026-12-28}}`, `{{time:2026-12-28T16:30}}`, `{{amount:11.40 EUR}}`, and the formatter writes them.

import type { Formatter } from "@/lib/format";

const MARKER = /\{\{\s*(date|time|amount):([^{}]*)\}\}/g;
// One whose end isn't there: the reply is still being written, or its start is all a list shows
const CUT = /\{(?:\{[^{}]*\}?)?$/;

/** What writes them: the formatter, or one that says them aloud. */
export type Writes = Pick<Formatter, "amount" | "day" | "when">;

function said(format: Writes, kind: string, value: string): string | null {
  if (kind === "amount") {
    const [amount = "", currency = ""] = value.split(" ");
    return Number.isFinite(Number(amount)) && /^[A-Z]{3}$/.test(currency)
      ? format.amount(Number(amount), currency)
      : null;
  }
  // At noon for a date alone, so it is the same day in any zone
  const at = kind === "date" ? `${value}T12:00:00` : value;
  if (Number.isNaN(Date.parse(at))) return null;
  return kind === "date" ? format.day(at) : format.when(at);
}

/** The text with each marker written the way you read it. One that can't be read stays as it is. */
export function written(format: Writes, text: string): string {
  return text
    .replace(MARKER, (whole, kind: string, value: string) => {
      return said(format, kind, value.trim()) ?? whole;
    })
    .replace(CUT, "");
}
