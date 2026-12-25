// Activity's place in the app: its address, its entry in Jess's menu (src/screens.ts), and Model and search costs.

import { createRoute } from "@tanstack/react-router";

import { ActivityScreen } from "@/routes/activity/activity";
import { CostsScreen } from "@/routes/costs/costs";
import { frameRoute } from "@/shell/frame-route";
import type { Screen } from "@/shell/registry";

const activityRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/activity",
  validateSearch: (search: Record<string, unknown>): { open?: string } =>
    typeof search.open === "string" ? { open: search.open } : {},
  component: function Activity() {
    return <ActivityScreen open={activityRoute.useSearch().open} />;
  },
});

const costsRoute = createRoute({
  getParentRoute: () => frameRoute,
  path: "/activity/costs",
  component: function Costs() {
    return <CostsScreen />;
  },
});

export const activityScreen = {
  entry: { label: "Activity", to: "/activity", icon: "history", place: "menu", order: 40 },
  route: activityRoute,
  more: [costsRoute],
} satisfies Screen;
