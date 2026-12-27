// The Brain's place in the app (src/screens.ts). `open`: a page, by its path, or `new`.

import { createRoute } from "@tanstack/react-router";

import { BrainScreen } from "@/routes/brain/brain";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const brainRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/brain",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Brain() {
    return <BrainScreen open={brainRoute.useSearch().open} />;
  },
});

export const brainScreen = {
  entry: { label: "Brain", to: "/brain", icon: "book", place: "menu", order: 30 },
  route: brainRoute,
} satisfies Screen;
