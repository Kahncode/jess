// A model's price and the jobs' names, in words (setup-notices.js, Tools and models).

import type { Formatter } from "@/lib/format";
import type { EmbeddingModel, JobModel, Model, Slot, SpeechModel, VoiceModel } from "./data";

// Providers bill by pieces of words, about four for three words
const WORDS_FOR_ONE = 0.75;

/** Dollars for a million words, from those for a million tokens. */
export const perWords = (format: Formatter, million: number) =>
  format.price(million / WORDS_FOR_ONE);

/** "About $5.30 per million words read, $27 written". */
export function priceWords(format: Formatter, model: Model): string {
  const { read_per_million: read, written_per_million: written } = model;
  if (read === 0 && written === 0) return "Free";
  return `About ${perWords(format, read)} per million words read, ${perWords(format, written)} written`;
}

/** "Cedar Large · about $5.30 read, $27 written, per million words": a model and its price in a list's one line. */
export function modelWords(format: Formatter, model: Model): string {
  const { name, read_per_million: read, written_per_million: written } = model;
  if (read === 0 && written === 0) return `${name} · free`;
  return `${name} · about ${perWords(format, read)} read, ${perWords(format, written)} written, per million words`;
}

/** "About $0.02 per million words read": it writes none. */
export function readWords(format: Formatter, { read_per_million: read }: EmbeddingModel): string {
  return read === 0 ? "Free" : `About ${perWords(format, read)} per million words read`;
}

/** "About $0.10 for an hour of talking". */
export function hourWords(format: Formatter, { per_hour: hour }: SpeechModel): string {
  return hour === 0 ? "Free" : `About ${format.price(hour)} for an hour of talking`;
}

/** "About $0.02 for a brief". */
export function briefWords(format: Formatter, { per_brief: brief }: VoiceModel): string {
  return brief === 0 ? "Free" : `About ${format.price(brief)} for a brief`;
}

/** A voice as its provider names it: "Anna". */
export const voiceName = (voice: string) => voice.slice(0, 1).toUpperCase() + voice.slice(1);

export const SLOTS: Record<Slot, { title: string; does: string }> = {
  main: { title: "Main model", does: "Talks with you and plans" },
  cheap: { title: "Cheap model", does: "Sorts and sums up" },
};

export const JOBS: Record<JobModel["role"], string> = {
  chat: "Conversation",
  planning: "Planning",
  drafting: "Drafting",
  research: "Research on the web",
  vision: "Pictures",
  classifier: "Sorting",
  summaries: "Summaries",
  speech_to_text: "Speech",
  embeddings: "Brain search",
  text_to_speech: "Reading aloud",
};

/** Whether the job calls Jess's own functions, which not every model can do. */
export const needsTools = (job: Slot | JobModel["role"]) =>
  job === "main" || job === "chat" || job === "planning" || job === "research";
