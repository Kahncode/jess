// The names of what a month's costs went to (jess-activity.js, Model and search costs).

import type { Schemas } from "@/api/client";
import type { CostLine } from "./data";

type Role = Schemas["RoleView"]["role"];

const USES: Record<Role, string> = {
  chat: "Conversations",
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

const GONE = {
  routine: "An automation since removed",
  project: "A project since removed",
  space: "A space since removed",
};

export function lineName({ kind, key, name }: CostLine): string {
  if (name) return name.slice(0, 1).toUpperCase() + name.slice(1);
  if (kind === "role") return USES[key as Role];
  if (kind === "model") return key ?? "";
  return key === null ? "In no space" : GONE[kind];
}

export const LIMIT_REACHED =
  "The limit is reached. What I do by myself has stopped until next month. I still answer what you type.";

export const NOT_AN_AMOUNT = "Type an amount in dollars, up to 100,000.";
