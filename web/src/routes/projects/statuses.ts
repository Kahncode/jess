// What an item's state and owner are called, in the order they are offered.

import type { Schemas } from "@/api/client";

export type Status = Schemas["Status"];
export type Owner = Schemas["Owner"];

/** Who an item is for, the assistant called `name`. */
export function owners(name: string): readonly { id: Owner; label: string }[] {
  return [
    { id: "you", label: "You" },
    { id: "jess", label: name },
    { id: "together", label: "Together" },
  ];
}

export const STATUSES: readonly { id: Status; label: string }[] = [
  { id: "not_started", label: "Not started" },
  { id: "planned", label: "Planned" },
  { id: "in_progress", label: "In progress" },
  { id: "waiting", label: "Waiting" },
  { id: "paused", label: "Set aside" },
  { id: "done", label: "Done" },
  { id: "dropped", label: "Dropped" },
];

/** Still to do: neither done nor dropped. */
export const OPEN: readonly Status[] = [
  "not_started",
  "planned",
  "in_progress",
  "waiting",
  "paused",
];
