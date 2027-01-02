// The words of a card that suggests a change of model (daily-1-items.js, "A better model"; D160): what it is about, what
// it brings and the two models side by side. The names are the provider's: they are only ever shown as text.

import type { Formatter } from "@/lib/format";
import type { Card } from "@/routes/inbox/data";
import { besideOf, type BesideOf } from "@/routes/inbox/time-words";
import type { JobModel } from "@/routes/models/data";
import { JOBS, perWords } from "@/routes/models/words";

type Models = BesideOf<"model">;

/** "your main model", "your model for drafting". */
function slotWords({ slot }: Models): string {
  if (slot === "main" || slot === "cheap") return `your ${slot} model`;
  return `your model for ${JOBS[slot as JobModel["role"]].toLowerCase()}`;
}

/** The card's title in a list. */
export function modelTitle(card: Card): string | undefined {
  const beside = besideOf(card, "model");
  if (!beside) return undefined;
  const what = slotWords(beside);
  return beside.ends_on
    ? `${what.charAt(0).toUpperCase()}${what.slice(1)} ends soon`
    : `Change ${what}?`;
}

/** What the change brings: "Better, and $3 less a month". */
export function modelGist(card: Card, format: Formatter): string | undefined {
  const beside = besideOf(card, "model");
  if (!beside) return undefined;
  if (beside.ends_on) return `On ${format.shortDay(`${beside.ends_on}T12:00:00`)}`;
  const cents = Math.round(100 * ((beside.yours.last_month ?? 0) - (beside.other.last_month ?? 0)));
  const saved = cents / 100;
  const less = `${format.dollars(saved >= 1 ? Math.round(saved) : saved)} less a month`;
  if (!beside.better) return less;
  return beside.costs_less ? `Better, and ${less}` : "Better, at about the same cost";
}

export interface SideBySide {
  heads: [string, string];
  /** What is compared, then of yours and of the other. */
  rows: [string, string, string][];
}

/** The two models, by what is known of either. */
export function sideBySide(format: Formatter, { yours, other }: Models): SideBySide {
  const words = (million: number) => perWords(format, million);
  const row = (
    name: string,
    key: Exclude<keyof typeof yours, "place" | "model" | "name">,
    write: (value: number) => string,
    ofOther = write,
  ): SideBySide["rows"] => {
    const [first, second] = [yours[key] ?? null, other[key] ?? null];
    if (first === null && second === null) return [];
    return [
      [name, first === null ? "None" : write(first), second === null ? "None" : ofOther(second)],
    ];
  };
  return {
    heads: [`${yours.name}, yours`, other.name],
    rows: [
      ...row("Public test score", "score", String),
      ...row("A million words read", "read_per_million", words),
      ...row("Written", "written_per_million", words),
      ...row("An hour of talking", "per_hour", (hour) => format.price(hour)),
      ...row(
        "Your last month",
        "last_month",
        (cost) => format.dollars(cost),
        (cost) => `About ${format.dollars(cost)}`,
      ),
    ],
  };
}
