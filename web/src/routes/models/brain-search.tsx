// The model that finds the brain's pages by what they mean (D135): a kind of its own, and optional. Without it, the
// brain is searched by words alone. In the onboarding and in Settings.

import type { ReactNode } from "react";

import { type Choices, type Picked, useModelWrites } from "./data";
import { ModelLine } from "./picker";
import { JOBS } from "./words";

const DOES = "Finds your notes by what they mean";

export function BrainSearch({
  choices,
  explained = false,
  cost,
}: {
  choices: Choices;
  /** Says what it does beside the model picked too, as the onboarding does. */
  explained?: boolean;
  /** What a model cost, at its line's end. */
  cost?: (model: Picked) => ReactNode;
}) {
  const { setJob } = useModelWrites();
  const job = choices.roles.find(({ role }) => role === "embeddings");
  if (!job) return null;
  const model = job.own[0] ?? null;
  return (
    <ModelLine
      title={JOBS[job.role]}
      does={explained && model ? DOES : undefined}
      without={`${DOES}. Without it, by the words in them`}
      model={model}
      kind="embeddings"
      cost={model && cost?.(model)}
      onPick={(picked) => setJob(job.role, picked)}
      reset={
        model
          ? { label: "Search by words alone", onReset: () => setJob(job.role, null) }
          : undefined
      }
    />
  );
}
