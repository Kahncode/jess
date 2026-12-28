// Your rituals (features §10, docs/as-built/rituals.md): each a routine made of parts, in their order, each on or off.
// Shown on a ritual's page in Automations and on the onboarding's card.

import { api, dataOf, type Schemas } from "@/api/client";
import { liveQuery } from "@/shell/live";

export type Ritual = Schemas["RitualListed"];
export type RitualSpec = Schemas["RitualSpec"];
export type PartView = Schemas["RitualPartView"];
export type PartSpec = Schemas["RitualPartSpec"];
export type OwnPart = Schemas["OwnPart"];
export type Schedule = Schemas["Schedule"];
export type Tried = Schemas["TriedPart"];

// Your windows, your time zone and the brain's pages are in it too, each changed by a change set; a run moves its time on
export const ritualsQuery = liveQuery({
  queryKey: ["rituals"],
  queryFn: async () => dataOf(await api.GET("/api/rituals")),
  tables: ["change_sets", "runs"],
});

// Fixed in each release
export const builtInQuery = liveQuery({
  queryKey: ["rituals", "parts"],
  queryFn: async () => dataOf(await api.GET("/api/rituals/parts")),
  tables: [],
});

/** What a try of a part gives, once its run ended. */
export const triedQuery = (runId: string) =>
  liveQuery({
    queryKey: ["rituals", "tries", runId],
    queryFn: async () =>
      dataOf(
        await api.GET("/api/rituals/parts/tries/{run_id}", { params: { path: { run_id: runId } } }),
      ),
    tables: ["runs"],
  });

export const slowBurnQuery = liveQuery({
  queryKey: ["slow-burn", "spaces"],
  queryFn: async () => dataOf(await api.GET("/api/slow-burn/spaces")),
  tables: ["spaces"],
});

/** Every part is off, or there is none: it doesn't run. */
export const isEmpty = (ritual: Ritual) => !ritual.parts.some((part) => part.is_on);

/** One Jess ships: it has parts built in. Those you add have only parts of your own. */
export const isShipped = (ritual: Ritual) =>
  ritual.parts.some(({ part }) => part.type === "built_in");

/** The weekly review: of those Jess ships, the one you answer. */
export const isReview = (ritual: Ritual) => isShipped(ritual) && ritual.answered;

/** The ritual as the API takes it. */
export const specOf = ({ name, schedule, answered, parts }: Ritual): RitualSpec => ({
  name,
  schedule,
  answered,
  parts: parts.map(({ id, is_on, part }) => ({ id, is_on, part })),
});

/** The list with the one at `from` a place up (-1) or down (1). */
export function moved<T>(list: readonly T[], from: number, by: -1 | 1): T[] {
  const next = [...list];
  const [one] = next.splice(from, 1);
  if (one !== undefined) next.splice(from + by, 0, one);
  return next;
}
