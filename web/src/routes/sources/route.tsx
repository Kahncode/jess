// The address of a source (jess/commands/sources/views.py writes the same): `passage` is the one to open it at.

import { createRoute } from "@tanstack/react-router";

import { SourcePage } from "@/routes/sources/source";
import { frameRoute } from "@/shell/frame-route";

const isPosition = (value: unknown): value is number =>
  typeof value === "number" && Number.isInteger(value) && value >= 0;

export const sourceRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/sources/$sourceId",
  validateSearch: (search: Record<string, unknown>): { passage?: number } =>
    isPosition(search.passage) ? { passage: search.passage } : {},
  component: function Source() {
    const { sourceId } = sourceRoute.useParams();
    const { passage } = sourceRoute.useSearch();
    return <SourcePage key={`${sourceId}:${String(passage)}`} id={sourceId} passage={passage} />;
  },
});
