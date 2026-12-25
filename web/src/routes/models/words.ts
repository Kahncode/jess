// A model's price and the jobs' names, in words (setup-notices.js, Tools and models).

import type { Formatter } from "@/lib/format";
import type { JobModel, Model, Slot, SpeechModel } from "./data";

// Providers bill by pieces of words, about four for three words
const WORDS_FOR_ONE = 0.75;

/** "About $5.30 per million words read, $27 written". */
export function priceWords(format: Formatter, model: Model): string {
  const { read_per_million: read, written_per_million: written } = model;
  if (read === 0 && written === 0) return "Free";
  const price = (million: number) => format.price(million / WORDS_FOR_ONE);
  return `About ${price(read)} per million words read, ${price(written)} written`;
}

/** "About $0.10 for an hour of talking". */
export function hourWords(format: Formatter, { per_hour: hour }: SpeechModel): string {
  return hour === 0 ? "Free" : `About ${format.price(hour)} for an hour of talking`;
}

export const SLOTS: Record<Slot, { title: string; does: string }> = {
  main: { title: "Main model", does: "Talks with you and plans" },
  cheap: { title: "Cheap model", does: "Sorts and sums up" },
};

export const JOBS: Record<JobModel["role"], string> = {
  chat: "Conversation",
  planning: "Planning",
  drafting: "Drafting",
  research: "Research",
  vision: "Pictures",
  classifier: "Sorting",
  summaries: "Summaries",
  speech_to_text: "Speech",
};

/** Whether the job calls Jess's own functions, which not every model can do. */
export const needsTools = (job: Slot | JobModel["role"]) =>
  job === "main" || job === "chat" || job === "planning";
