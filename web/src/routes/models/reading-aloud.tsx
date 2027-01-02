// The model that reads aloud, with its voice (D132): a kind of its own, and optional. Without it there is no Listen
// anywhere. In the onboarding and in Settings, with Listen to try it.

import type { ReactNode } from "react";

import { Listen } from "@/shell/listen";
import { type Choices, type Picked, useModelWrites } from "./data";
import { ModelLine } from "./picker";
import { JOBS } from "./words";

const DOES = "Reads what I write to you";
const SAMPLE = "Hello. This is how I sound when I read to you.";

export function ReadingAloud({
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
  const job = choices.roles.find(({ role }) => role === "text_to_speech");
  if (!job) return null;
  const model = job.own[0] ?? null;
  return (
    <ModelLine
      title={JOBS[job.role]}
      does={explained && model ? DOES : undefined}
      without={`${DOES}. Without it, there is no Listen`}
      model={model}
      kind="voice"
      cost={model && cost?.(model)}
      listen={model && <Listen id="voice-sample" text={SAMPLE} what="this voice" />}
      onPick={(picked) => setJob(job.role, picked)}
      voice={{
        picked: job.voice ?? null,
        onPick: ({ place, model }, voice) => setJob(job.role, { place, model }, voice),
      }}
      reset={
        model ? { label: "Read nothing aloud", onReset: () => setJob(job.role, null) } : undefined
      }
    />
  );
}
