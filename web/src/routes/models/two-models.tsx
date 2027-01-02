// The main and the cheap model, each with its price, to change: in the onboarding and in Settings.

import type { ReactNode } from "react";

import { type Choices, type Picked, type Slot, useModelWrites } from "./data";
import { ModelLine } from "./picker";
import { needsTools, SLOTS } from "./words";

export function TwoModels({
  choices,
  cost,
}: {
  choices: Choices;
  /** What a model cost, at its line's end. */
  cost?: (model: Picked) => ReactNode;
}) {
  const { pick } = useModelWrites();
  return (["main", "cheap"] satisfies Slot[]).map((slot) => {
    const model = choices[slot][0] ?? null;
    return (
      <ModelLine
        key={slot}
        {...SLOTS[slot]}
        model={model}
        tools={needsTools(slot)}
        cost={model && cost?.(model)}
        onPick={(picked) => pick(slot, picked)}
      />
    );
  });
}
